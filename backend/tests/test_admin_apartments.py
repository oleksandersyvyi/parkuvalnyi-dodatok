import uuid

from httpx import AsyncClient
from sqlalchemy import text, update

from app.models.clients import ParkingSpot
from tests.admin_utils import ADMIN_API, admin_headers, audit_entries
from tests.conftest import DbHandles, Factory


def _cars(spots: list[dict]) -> list[str | None]:
    return [spot["vehicle_id"] for spot in spots]


async def test_new_resident_gets_two_spots_for_first_cars(api: AsyncClient, factory: Factory, db: DbHandles) -> None:
    _, headers = await admin_headers(api, factory, role="manager")
    number = (await factory.apartment()).number + 1

    created = await api.post(
        f"{ADMIN_API}/clients",
        headers=headers,
        json={"phone": "+380990006700", "first_name": "Мешканець", "last_name": "Новий", "apartment_number": number},
    )
    assert created.status_code == 201, created.text
    assert created.json()["apartment_number"] == number
    client_id = created.json()["id"]
    detail_url = f"{ADMIN_API}/clients/{client_id}"

    detail = (await api.get(detail_url, headers=headers)).json()
    assert _cars(detail["parking_spots"]) == [None, None]

    vehicles = []
    for plate in ("AA6700AA", "AA6701AA", "AA6702AA"):
        vehicle = await api.post(f"{detail_url}/vehicles", headers=headers, json={"plate_number": plate})
        assert vehicle.status_code == 201, vehicle.text
        vehicles.append(vehicle.json()["id"])

    detail = (await api.get(detail_url, headers=headers)).json()
    assert _cars(detail["parking_spots"]) == vehicles[:2]
    assert [spot["plate_number"] for spot in detail["parking_spots"]] == ["AA6700AA", "AA6701AA"]

    entries = await audit_entries(db, "client.create")
    assert entries[-1].details["apartment_number"] == number


async def test_moving_resident_takes_cars_along(api: AsyncClient, factory: Factory) -> None:
    _, headers = await admin_headers(api, factory, role="manager")
    client = await factory.client()
    old_spot = await factory.parking(client, await factory.vehicle(client))
    car_id = str(old_spot.vehicle_id)
    old_apartment = await factory.apartment_of(client)
    number = (await factory.apartment()).number + 1

    moved = await api.patch(f"{ADMIN_API}/clients/{client.id}", headers=headers, json={"apartment_number": number})
    assert moved.status_code == 200, moved.text
    assert moved.json()["apartment_number"] == number

    detail = (await api.get(f"{ADMIN_API}/clients/{client.id}", headers=headers)).json()
    assert _cars(detail["parking_spots"]) == [car_id, None]
    assert str(old_spot.id) not in [spot["id"] for spot in detail["parking_spots"]]
    released = await factory.spots_of(old_apartment)
    assert len(released) == 2 and all(spot.vehicle_id is None for spot in released)

    unlinked = await api.patch(f"{ADMIN_API}/clients/{client.id}", headers=headers, json={"apartment_number": None})
    assert unlinked.status_code == 200, unlinked.text
    assert unlinked.json()["apartment_number"] is None
    detail = (await api.get(f"{ADMIN_API}/clients/{client.id}", headers=headers)).json()
    assert detail["parking_spots"] == []


async def test_neighbour_car_fills_spot_when_owner_leaves(api: AsyncClient, factory: Factory) -> None:
    _, headers = await admin_headers(api, factory, role="manager")
    owner = await factory.client()
    spot = await factory.parking(owner, await factory.vehicle(owner))
    await factory.vehicle(owner)
    apartment = await factory.apartment_of(owner)
    neighbour = await factory.client()
    await factory.link(neighbour, apartment)
    neighbour_car = await factory.vehicle(neighbour)
    assert neighbour_car.id not in [item.vehicle_id for item in await factory.spots_of(apartment)]

    response = await api.patch(f"{ADMIN_API}/clients/{owner.id}", headers=headers, json={"apartment_number": None})
    assert response.status_code == 200, response.text
    spots = await factory.spots_of(apartment)
    assert spots[0].id == spot.id
    assert [item.vehicle_id for item in spots] == [neighbour_car.id, None]


async def test_apartments_list_shows_spots_cars_and_residents(api: AsyncClient, factory: Factory) -> None:
    _, headers = await admin_headers(api, factory, role="operator")
    client = await factory.client()
    spot = await factory.parking(client, await factory.vehicle(client))
    apartment = await factory.apartment_of(client)

    response = await api.get(f"{ADMIN_API}/apartments", headers=headers)
    assert response.status_code == 200, response.text
    [item] = [item for item in response.json() if item["number"] == apartment.number]
    assert [entry["code"] for entry in item["parking_spots"]] == [entry.code for entry in await factory.spots_of(apartment)]
    assert item["parking_spots"][0]["code"] == spot.code
    assert _cars(item["parking_spots"]) == [str(spot.vehicle_id), None]
    assert [resident["id"] for resident in item["residents"]] == [str(client.id)]


async def test_move_release_and_assign_apartment_spots(api: AsyncClient, factory: Factory, db: DbHandles) -> None:
    _, headers = await admin_headers(api, factory, role="manager")
    client = await factory.client()
    old_spot = await factory.parking(client, await factory.vehicle(client))
    apartment = await factory.apartment_of(client)
    free = await factory.spot()
    base = f"{ADMIN_API}/apartments/{apartment.id}/parking-spots"

    moved = await api.put(f"{base}/{old_spot.id}", headers=headers, json={"spot_id": str(free.id)})
    assert moved.status_code == 200, moved.text
    by_id = {item["id"]: item for item in moved.json()["parking_spots"]}
    assert str(old_spot.id) not in by_id
    assert by_id[str(free.id)]["vehicle_id"] == str(old_spot.vehicle_id)
    spots = {item["id"]: item for item in (await api.get(f"{ADMIN_API}/parking-spots", headers=headers)).json()}
    assert spots[str(old_spot.id)]["apartment_id"] is None
    assert spots[str(old_spot.id)]["vehicle_id"] is None
    entries = await audit_entries(db, "apartment.spot_move")
    assert entries[-1].details == {"number": apartment.number, "from": old_spot.code, "to": free.code}

    limit = await api.post(base, headers=headers, json={"spot_id": str(old_spot.id)})
    assert limit.status_code == 409
    assert limit.json()["detail"] == "apartment_spot_limit"

    released = await api.delete(f"{base}/{free.id}", headers=headers)
    assert released.status_code == 204, released.text
    remaining = (await api.get(f"{ADMIN_API}/apartments", headers=headers)).json()
    [item] = [item for item in remaining if item["number"] == apartment.number]
    assert _cars(item["parking_spots"]) == [str(old_spot.vehicle_id)]
    entries = await audit_entries(db, "apartment.spot_release")
    assert entries[-1].details == {"number": apartment.number, "spot_code": free.code}

    assigned = await api.post(base, headers=headers, json={"spot_id": str(old_spot.id)})
    assert assigned.status_code == 201, assigned.text
    assert {item["id"] for item in assigned.json()["parking_spots"]} >= {str(old_spot.id)}
    assert len(assigned.json()["parking_spots"]) == 2
    entries = await audit_entries(db, "apartment.spot_assign")
    assert entries[-1].details == {"number": apartment.number, "spot_code": old_spot.code}


async def test_apartment_spot_conflicts(api: AsyncClient, factory: Factory) -> None:
    _, headers = await admin_headers(api, factory, role="manager")
    client = await factory.client()
    own = await factory.parking(client)
    apartment = await factory.apartment_of(client)
    other = await factory.client()
    taken = await factory.parking(other)
    inactive = await factory.spot(is_active=False)
    base = f"{ADMIN_API}/apartments/{apartment.id}/parking-spots"

    for spot_id, code in ((taken.id, "spot_taken"), (inactive.id, "spot_inactive"), (uuid.uuid4(), "spot_not_found")):
        response = await api.put(f"{base}/{own.id}", headers=headers, json={"spot_id": str(spot_id)})
        assert response.status_code == 409, response.text
        assert response.json()["detail"] == code

    foreign = await api.put(f"{base}/{taken.id}", headers=headers, json={"spot_id": str((await factory.spot()).id)})
    assert foreign.status_code == 404
    assert foreign.json()["detail"] == "spot_not_found"
    not_own = await api.delete(f"{base}/{taken.id}", headers=headers)
    assert not_own.status_code == 404

    missing = await api.post(
        f"{ADMIN_API}/apartments/{uuid.uuid4()}/parking-spots", headers=headers, json={"spot_id": str(inactive.id)}
    )
    assert missing.status_code == 404
    assert missing.json()["detail"] == "apartment_not_found"


async def test_apartment_number_is_validated(api: AsyncClient, factory: Factory) -> None:
    _, headers = await admin_headers(api, factory, role="manager")
    for number in (0, 10000):
        response = await api.post(
            f"{ADMIN_API}/clients",
            headers=headers,
            json={"phone": "+380990006701", "first_name": "А", "last_name": "Б", "apartment_number": number},
        )
        assert response.status_code == 422


async def test_delete_empty_apartment_releases_spots(api: AsyncClient, factory: Factory, db: DbHandles) -> None:
    _, headers = await admin_headers(api, factory, role="manager")
    client = await factory.client()
    await factory.parking(client, await factory.vehicle(client))
    apartment = await factory.apartment_of(client)
    spots = await factory.spots_of(apartment)
    url = f"{ADMIN_API}/apartments/{apartment.id}"

    blocked = await api.delete(url, headers=headers)
    assert blocked.status_code == 409
    assert blocked.json()["detail"] == "apartment_has_residents"

    unlinked = await api.patch(f"{ADMIN_API}/clients/{client.id}", headers=headers, json={"apartment_number": None})
    assert unlinked.status_code == 200, unlinked.text

    deleted = await api.delete(url, headers=headers)
    assert deleted.status_code == 204, deleted.text
    listed = {item["id"]: item for item in (await api.get(f"{ADMIN_API}/parking-spots", headers=headers)).json()}
    for spot in spots:
        assert listed[str(spot.id)]["apartment_id"] is None
        assert listed[str(spot.id)]["vehicle_id"] is None
    apartments = (await api.get(f"{ADMIN_API}/apartments", headers=headers)).json()
    assert apartment.number not in [item["number"] for item in apartments]

    entries = await audit_entries(db, "apartment.delete")
    assert entries[-1].details == {"number": apartment.number, "spot_codes": [spot.code for spot in spots]}

    missing = await api.delete(url, headers=headers)
    assert missing.status_code == 404
    assert missing.json()["detail"] == "apartment_not_found"


async def test_operator_cannot_change_apartments(api: AsyncClient, factory: Factory) -> None:
    _, headers = await admin_headers(api, factory, role="operator")
    apartment = await factory.apartment()
    base = f"{ADMIN_API}/apartments/{apartment.id}"
    responses = [
        await api.delete(base, headers=headers),
        await api.post(f"{base}/parking-spots", headers=headers, json={"spot_id": str(uuid.uuid4())}),
        await api.put(f"{base}/parking-spots/{uuid.uuid4()}", headers=headers, json={"spot_id": str(uuid.uuid4())}),
        await api.delete(f"{base}/parking-spots/{uuid.uuid4()}", headers=headers),
    ]
    assert [response.status_code for response in responses] == [403, 403, 403, 403]


async def test_new_resident_is_not_given_special_spots(api: AsyncClient, factory: Factory, db: DbHandles) -> None:
    _, headers = await admin_headers(api, factory, role="manager")
    await db.clients.execute(text("RESET ROLE"))
    await db.clients.execute(
        update(ParkingSpot)
        .where(ParkingSpot.apartment_id.is_(None), ParkingSpot.spot_type == "standard")
        .values(is_active=False)
    )
    await db.clients.commit()
    await factory.spot(spot_type="ev")
    last_standard = await factory.spot()
    number = (await factory.apartment()).number + 1

    created = await api.post(
        f"{ADMIN_API}/clients",
        headers=headers,
        json={"phone": "+380990006702", "first_name": "Мешканець", "last_name": "Звичайний", "apartment_number": number},
    )
    assert created.status_code == 201, created.text
    detail = (await api.get(f"{ADMIN_API}/clients/{created.json()['id']}", headers=headers)).json()
    assert detail["apartment_number"] == number
    assert [spot["code"] for spot in detail["parking_spots"]] == [last_standard.code]

    free = await factory.spot()
    [item] = [item for item in (await api.get(f"{ADMIN_API}/apartments", headers=headers)).json() if item["number"] == number]
    assigned = await api.post(
        f"{ADMIN_API}/apartments/{item['id']}/parking-spots", headers=headers, json={"spot_id": str(free.id)}
    )
    assert assigned.status_code == 201, assigned.text
    assert sorted(spot["code"] for spot in assigned.json()["parking_spots"]) == sorted([last_standard.code, free.code])
