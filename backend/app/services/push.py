import logging
import re
import uuid
from dataclasses import dataclass
from typing import Protocol

import httpx
from fastapi import Request
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings, get_settings
from app.models.clients import ClientDevice

EXPO_TOKEN = re.compile(r"^Expo(nent)?PushToken\[[^\]]+\]$")
PUSH_TITLE = "Брама"
logger = logging.getLogger("brama.push")


@dataclass(frozen=True)
class PushMessage:
    token: str
    title: str
    body: str


@dataclass(frozen=True)
class PushNotice:
    client_id: uuid.UUID
    text: str


class PushSender(Protocol):
    async def send(self, messages: list[PushMessage]) -> None: ...


class ExpoPushSender:
    def __init__(self, url: str, timeout: float = 5.0) -> None:
        self._url = url
        self._timeout = timeout

    async def send(self, messages: list[PushMessage]) -> None:
        if not messages:
            return
        payload = [
            {"to": message.token, "title": message.title, "body": message.body, "sound": "default"}
            for message in messages
        ]
        try:
            async with httpx.AsyncClient(timeout=self._timeout) as client:
                response = await client.post(self._url, json=payload, headers={"Accept": "application/json"})
        except Exception as exc:
            logger.warning("push delivery failed: %s", exc)
            return
        if response.status_code >= 400:
            logger.warning("push service answered %s", response.status_code)
            return
        try:
            tickets = response.json().get("data") or []
        except Exception:
            return
        failed = [ticket for ticket in tickets if isinstance(ticket, dict) and ticket.get("status") == "error"]
        if failed:
            logger.warning("push service rejected %s of %s messages", len(failed), len(messages))


class DisabledPushSender:
    async def send(self, messages: list[PushMessage]) -> None:
        return None


def get_push_sender(request: Request) -> PushSender:
    sender = getattr(request.app.state, "push_sender", None)
    if sender is not None:
        return sender
    settings = get_settings()
    if not settings.push_notifications_enabled:
        return DisabledPushSender()
    return ExpoPushSender(settings.expo_push_url)


async def push_messages(session: AsyncSession, settings: Settings, notice: PushNotice) -> list[PushMessage]:
    tokens = [
        token
        for token in await session.scalars(
            select(ClientDevice.push_token).where(
                ClientDevice.client_id == notice.client_id, ClientDevice.push_token.is_not(None)
            )
        )
        if token and EXPO_TOKEN.fullmatch(token)
    ]
    if not tokens:
        return []
    clock = await session.scalar(
        select(func.to_char(func.timezone(settings.local_timezone, func.clock_timestamp()), "HH24:MI"))
    )
    body = f"{notice.text} о {clock}"
    return [PushMessage(token=token, title=PUSH_TITLE, body=body) for token in sorted(set(tokens))]
