"""UI-independent data models shared by the Telegram service and widgets."""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import date, datetime
from enum import Enum
from typing import Callable


class ChatKind(str, Enum):
    USER = "user"
    GROUP = "group"
    CHANNEL = "channel"
    BOT = "bot"


class MediaKind(str, Enum):
    PHOTO = "photo"
    VIDEO = "video"
    AUDIO = "audio"
    VOICE = "voice"
    DOCUMENT = "document"
    STICKER = "sticker"
    OTHER = "other"


MEDIA_LABEL_KEYS: dict[MediaKind, str] = {
    MediaKind.PHOTO: "media_photo",
    MediaKind.VIDEO: "media_video",
    MediaKind.AUDIO: "media_audio",
    MediaKind.VOICE: "media_voice",
    MediaKind.DOCUMENT: "media_document",
    MediaKind.STICKER: "media_sticker",
    MediaKind.OTHER: "media_other",
}

MEDIA_EMOJI: dict[MediaKind, str] = {
    MediaKind.PHOTO: "📷",
    MediaKind.VIDEO: "🎬",
    MediaKind.AUDIO: "🎵",
    MediaKind.VOICE: "🎤",
    MediaKind.DOCUMENT: "📄",
    MediaKind.STICKER: "🙂",
    MediaKind.OTHER: "📎",
}

SERVICE_ACTION_KEYS: dict[str, str] = {
    "MessageActionChatAddUser": "service_add_user",
    "MessageActionChatJoinedByLink": "service_joined_by_link",
    "MessageActionChatDeleteUser": "service_delete_user",
    "MessageActionChatCreate": "service_chat_create",
    "MessageActionChatEditTitle": "service_chat_edit_title",
    "MessageActionChatEditPhoto": "service_chat_edit_photo",
    "MessageActionChatDeletePhoto": "service_chat_delete_photo",
    "MessageActionPinMessage": "service_pin_message",
    "MessageActionChannelCreate": "service_channel_create",
    "MessageActionChannelMigrateFrom": "service_channel_migrate",
    "MessageActionChatMigrateTo": "service_chat_migrate",
}

CHAT_KIND_KEYS: dict[ChatKind, str] = {
    ChatKind.USER: "chat_user",
    ChatKind.GROUP: "chat_group",
    ChatKind.CHANNEL: "chat_channel",
    ChatKind.BOT: "chat_bot",
}


@dataclass(frozen=True)
class Chat:
    id: int
    title: str
    kind: ChatKind
    unread: int = 0
    last_text: str = ""
    last_date: datetime | None = None
    pinned: bool = False
    muted: bool = False
    online: bool = False
    username: str | None = None
    last_service_action: str | None = None

    @property
    def initials(self) -> str:
        parts = [part for part in self.title.split() if part]
        if len(parts) >= 2:
            return (parts[0][0] + parts[1][0]).upper()
        if parts:
            return parts[0][:2].upper()
        return "?"

    @property
    def sort_key(self) -> tuple[bool, float]:
        timestamp = self.last_date.timestamp() if self.last_date else 0.0
        return (not self.pinned, -timestamp)

    def with_updates(self, **changes: object) -> "Chat":
        return replace(self, **changes)


@dataclass(frozen=True)
class Message:
    id: int
    text: str
    out: bool
    date: datetime
    sender_name: str = ""
    sender_id: int | None = None
    media: MediaKind | None = None
    edited: bool = False
    reply_to_id: int | None = None
    service: bool = False
    service_action: str | None = None

    def service_label(self, t: Callable[[str], str]) -> str:
        if self.service_action:
            return t(SERVICE_ACTION_KEYS.get(self.service_action, "service_message"))
        return self.text or t("service_message")

    def preview_text(
        self, limit: int = 80, t: Callable[[str], str] | None = None
    ) -> str:
        if self.text:
            return truncate(self.text.replace("\n", " "), limit)
        if self.media:
            return MEDIA_EMOJI.get(self.media, "")
        if self.service and t is not None:
            return truncate(self.service_label(t).replace("\n", " "), limit)
        return ""


@dataclass(frozen=True)
class Me:
    id: int
    first_name: str = ""
    last_name: str = ""
    username: str | None = None
    phone: str | None = None

    @property
    def display_name(self) -> str:
        full = f"{self.first_name} {self.last_name}".strip()
        return full or (f"@{self.username}" if self.username else str(self.id))


@dataclass(frozen=True)
class Incoming:
    """A live update delivered by the Telegram service."""

    chat: Chat
    message: Message


def local_time(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value
    return value.astimezone()


def format_time(value: datetime | None) -> str:
    if value is None:
        return ""
    return local_time(value).strftime("%H:%M")


def format_chat_time(value: datetime | None, t: Callable[[str], str]) -> str:
    if value is None:
        return ""
    local = local_time(value)
    today = date.today()
    delta = (today - local.date()).days
    if delta == 0:
        return local.strftime("%H:%M")
    if delta == 1:
        return t("yesterday")
    if local.year == today.year:
        return local.strftime("%d.%m")
    return local.strftime("%d.%m.%y")


def format_date_label(value: datetime, t: Callable[[str], str]) -> str:
    local = local_time(value)
    today = date.today()
    delta = (today - local.date()).days
    if delta == 0:
        return t("today")
    if delta == 1:
        return t("yesterday")
    if local.year == today.year:
        return local.strftime("%d.%m")
    return local.strftime("%d.%m.%Y")


def truncate(value: str, limit: int) -> str:
    value = value.strip()
    if len(value) <= limit:
        return value
    return value[: max(0, limit - 1)].rstrip() + "…"
