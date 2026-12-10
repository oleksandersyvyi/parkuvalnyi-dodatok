import { ApiError } from '@/api/client';
import type {
  DenialReason,
  GateDirection,
  GateRequestStatus,
  GuestPassState,
  ParkingSpot,
  Presence,
} from '@/api/types';
import { formatPlate, formatSince } from '@/format';

export const noApartmentMessage = 'Акаунт не прив’язаний до квартири';

export const noParkingSpotMessage = 'За квартирою ще не закріплено паркомісця';

const errorMessages: Record<string, string> = {
  invalid_credentials: 'Невірний телефон або пароль',
  account_locked: 'Забагато невдалих спроб. Спробуйте через 15 хвилин',
  account_inactive: 'Акаунт неактивний. Зверніться до адміністратора будинку',
  network_error: 'Немає зв’язку з сервером. Перевірте інтернет',
  validation_error: 'Перевірте введені дані',
  invalid_current_password: 'Поточний пароль невірний',
  plate_taken: 'Авто з таким номером уже зареєстроване',
  vehicle_limit_reached: 'Можна додати не більше 5 авто',
  vehicle_not_found: 'Авто не знайдено',
  plate_registered: 'Це авто вже стоїть на паркомісці вашої квартири, перепустка не потрібна',
  vehicle_already_on_spot: 'Це авто вже стоїть на іншому паркомісці квартири',
  spot_not_found: 'Паркомісця вже змінилися. Оновіть екран',
  no_parking_spot: noParkingSpotMessage,
  guest_pass_exists: 'Перепустка на цей день уже є',
  guest_pass_limit_reached: 'Можна мати не більше 5 активних перепусток',
  guest_date_out_of_range: 'Оберіть дату від сьогодні до 30 днів наперед',
  guest_pass_not_found: 'Перепустку не знайдено',
  gate_not_found: 'Ворота недоступні',
  gate_request_conflict: 'Запит уже обробляється',
  idempotency_key_reused: 'Запит уже обробляється',
  session_expired: 'Сесія завершилась. Увійдіть знову',
  invalid_token: 'Сесія завершилась. Увійдіть знову',
  not_authenticated: 'Сесія завершилась. Увійдіть знову',
};

export const denialMessages: Record<DenialReason, string> = {
  no_parking_spot: 'Авто не закріплене за паркомісцем квартири',
  gate_unavailable: 'Ворота на обслуговуванні',
  rate_limited: 'Ворота вже відкриваються',
  client_inactive: 'Акаунт неактивний',
  out_of_range: 'Ви задалеко від воріт',
  location_required: 'Увімкніть геолокацію, щоб відкрити ворота',
  blacklisted: 'Цей номер у чорному списку',
  already_inside: 'Ви вже на парковці. Спершу виїдьте',
};

export const requestStatusLabels: Record<GateRequestStatus, string> = {
  pending: 'Очікує',
  sent: 'Надіслано',
  opened: 'Відкрито',
  denied: 'Відмовлено',
  failed: 'Збій',
  expired: 'Не підтверджено',
};

export const gateNoAnswerMessage = 'Ворота не відповіли. Спробуйте ще раз';

export const locatingMessage = 'Визначаю місцезнаходження…';

export const guestLabel = 'Гість';

export const guestPassStateLabels: Record<GuestPassState, string> = {
  active: 'Діє',
  upcoming: 'Запланована',
  expired: 'Минула',
  cancelled: 'Анульована',
};

export const directionLabels: Record<GateDirection, string> = {
  entry: 'В’їзд',
  exit: 'Виїзд',
  both: 'В’їзд і виїзд',
};

export function guestEntryLabel(plate: string | null | undefined): string {
  return plate ? `${guestLabel} ${formatPlate(plate)}` : guestLabel;
}

export function spotVehicleLabel(spot: ParkingSpot): string {
  return spot.vehicle_id && spot.plate_number ? formatPlate(spot.plate_number) : 'вільне';
}

export function spotsLabel(spots: ParkingSpot[]): string {
  const list = spots.map((spot) => `${spot.code} · ${spotVehicleLabel(spot)}`).join(', ');
  return `${spots.length === 1 ? 'Місце' : 'Місця'} ${list}`;
}

export function presenceLabel(item: Presence): string {
  const since = `з ${formatSince(item.entered_at)}`;
  const plate = item.plate_number ? formatPlate(item.plate_number) : null;
  if (item.subject === 'guest') {
    return [`${guestLabel} на парковці ${since}`, plate].filter(Boolean).join(' · ');
  }
  return [`На парковці ${since}`, plate].filter(Boolean).join(' · ');
}

export function errorMessage(error: unknown): string {
  if (error instanceof ApiError) {
    return errorMessages[error.code] ?? 'Щось пішло не так. Спробуйте ще раз';
  }
  return 'Щось пішло не так. Спробуйте ще раз';
}
