"""Thin async wrapper around Telethon, independent from the TUI."""

from __future__ import annotations

import asyncio
import logging
import os
import sqlite3
from collections.abc import Awaitable, Callable
from datetime import datetime
from typing import Any

from telethon import TelegramClient, events, utils
from telethon.errors import (
    AuthKeyUnregisteredError,
    FloodWaitError,
    PasswordHashInvalidError,
    PhoneCodeExpiredError,
    PhoneCodeInvalidError,
    PhoneNumberInvalidError,
    RPCError,
    SessionPasswordNeededError,
)
from telethon.tl import types as tl_types
from telethon.tl.custom.dialog import Dialog

from .. import __version__
from ..config import Config
from ..i18n import I18N
from .models import (
    MEDIA_EMOJI,
    Chat,
    ChatKind,
    Incoming,
    Me,
    MediaKind,
    Message,
    truncate,
)

logger = logging.getLogger("tgcli.telegram")


class TelegramError(RuntimeError):
    """A user-facing Telegram error."""


class PasswordNeeded(TelegramError):
    """Two-factor authentication is required."""


def disable_eager_task_factory() -> None:
    """Work around Telethon breaking under Textual's eager task factory.

    Python 3.12+ can start new tasks immediately (eagerly). Textual enables
    ``asyncio.eager_task_factory`` for its event loop, but Telethon's
    ``MTProtoSender`` creates its send/receive loop tasks *before* setting
    the internal ``_user_connected`` flag. With eager tasks those loops run
    too early, see ``_user_connected == False`` and exit at once, so the
    first request in ``connect()`` never receives a response and the login
    screen reports a network error after a 30 second timeout.

    The default factory starts tasks on the next event loop tick, which is
    the behaviour Telethon expects. We clear any custom factory rather than
    comparing identities: Textual (or another wrapper) may install a
    ``create_eager_task_factory``-produced callable instead of the plain
    ``asyncio.eager_task_factory`` object.
    """
    loop = asyncio.get_running_loop()
    factory = loop.get_task_factory()
    if factory is None:
        return
    loop.set_task_factory(None)
    logger.info("cleared custom asyncio task factory %r for Telethon", factory)


def _friendly_error(exc: BaseException, language: str = "ru") -> str:
    t = I18N(language)
    if isinstance(exc, FloodWaitError):
        return t("flood_wait", seconds=exc.seconds)
    if isinstance(exc, PhoneNumberInvalidError):
        return t("error_bad_phone")
    if isinstance(exc, PhoneCodeInvalidError):
        return t("error_bad_code")
    if isinstance(exc, PhoneCodeExpiredError):
        return t("error_code_expired")
    if isinstance(exc, PasswordHashInvalidError):
        return t("error_bad_password")
    if isinstance(exc, AuthKeyUnregisteredError):
        return t("error_session_invalid")
    if isinstance(exc, sqlite3.OperationalError) and "locked" in str(exc).lower():
        return t("error_session_locked")
    if isinstance(exc, (ConnectionError, OSError, TimeoutError)):
        return t("error_no_connection")
    if isinstance(exc, RPCError):
        return t("error_rpc", error=str(exc))
    return str(exc) or exc.__class__.__name__


class TelegramService:
    """All Telegram I/O used by the TUI."""

    #: How many times to retry the initial connection before giving up.
    CONNECT_ATTEMPTS = 2
    #: Per-attempt timeout, kept below the login screen's 30 second budget.
    CONNECT_ATTEMPT_TIMEOUT = 10.0

    def __init__(self, config: Config) -> None:
        self.config = config
        config.session_path.parent.mkdir(parents=True, exist_ok=True)
        self._i18n = I18N(config.settings.language)
        language = self._i18n.language
        self._client = TelegramClient(
            str(config.session_path),
            config.api_id,
            config.api_hash,
            device_model="TG CLI",
            system_version="Textual",
            app_version=__version__,
            lang_code=language,
            system_lang_code=language,
        )
        self._secure_session_file()
        self._peers: dict[int, Any] = {}
        self._sender_names: dict[int, str] = {}
        self._me: Me | None = None
        self._phone: str | None = None
        self._phone_code_hash: str | None = None
        self._handler_registered = False
        self._message_handler: Callable[[Incoming], Awaitable[None]] | None = None
        self._needs_reconnect = False
        self._on_connection_change: Callable[[bool], None] | None = None
        self._connection_state: bool | None = None

    def _error(self, exc: BaseException) -> str:
        t = getattr(self, "_i18n", None) or I18N("ru")
        return _friendly_error(exc, t.language)

    def _secure_session_file(self) -> None:
        """Keep the Telethon session (auth key) readable only by the owner."""
        config = getattr(self, "config", None)
        if config is None:
            return
        try:
            if config.session_path.exists():
                os.chmod(config.session_path, 0o600)
        except OSError:
            logger.debug("could not restrict session file permissions", exc_info=True)

    def is_connected(self) -> bool:
        return self._client.is_connected()

    def set_connection_handler(
        self, handler: Callable[[bool], None] | None
    ) -> None:
        """Register a callback invoked when the connection state changes."""
        self._on_connection_change = handler
        state = getattr(self, "_connection_state", None)
        if handler is not None and state is not None:
            try:
                handler(state)
            except Exception:
                logger.debug("connection handler failed", exc_info=True)

    def _set_connection_state(self, connected: bool) -> None:
        if getattr(self, "_connection_state", None) == connected:
            return
        self._connection_state = connected
        handler = getattr(self, "_on_connection_change", None)
        if handler is not None:
            try:
                handler(connected)
            except Exception:
                logger.debug("connection handler failed", exc_info=True)

    @staticmethod
    def _is_network_error(exc: BaseException) -> bool:
        return isinstance(exc, (ConnectionError, TimeoutError))

    async def _request(
        self,
        action: Callable[[], Awaitable[Any]],
        *,
        retry: bool = True,
    ) -> Any:
        """Ensure a live connection, retrying idempotent requests once."""
        last_exc: BaseException | None = None
        for attempt in (0, 1):
            try:
                await self._ensure_connected()
                return await action()
            except TelegramError:
                raise
            except Exception as exc:
                last_exc = exc
                if self._is_network_error(exc):
                    self._set_connection_state(False)
                if retry and attempt == 0 and self._is_network_error(exc):
                    logger.warning("request failed with network error; reconnecting: %s", exc)
                    await self.reset_connection()
                    continue
                raise
        assert last_exc is not None
        raise last_exc

    # ------------------------------------------------------------------ auth
    async def is_authorized(self) -> bool:
        return self._client.is_connected() and await self._client.is_user_authorized()

    @property
    def me(self) -> Me | None:
        return self._me

    def set_message_handler(
        self, handler: Callable[[Incoming], Awaitable[None]] | None
    ) -> None:
        self._message_handler = handler

    def _t(self, key: str, **kwargs: Any) -> str:
        t = getattr(self, "_i18n", None) or I18N("ru")
        return t(key, **kwargs)

    async def connect(self) -> bool:
        """Connect and return True if the saved session is already authorized."""
        try:
            await self._ensure_connected()
            self._register_handler()
            if await self._client.is_user_authorized():
                raw_me = await self._client.get_me()
                self._me = self._map_me(raw_me)
                self._set_connection_state(True)
                return True
            self._set_connection_state(True)
            return False
        except TelegramError:
            raise
        except Exception as exc:  # pragma: no cover - depends on network/session
            if self._is_network_error(exc):
                self._set_connection_state(False)
            logger.exception("connect failed")
            raise TelegramError(self._error(exc)) from exc

    async def reset_connection(self) -> None:
        """Drop the current connection so the next request reconnects cleanly.

        Cancelling a timed-out ``connect()`` can leave Telethon's sender in a
        half-connected state where ``is_connected()`` is true but sending
        raises ``ConnectionError``. Forcing a disconnect here avoids that.
        """
        self._needs_reconnect = True
        try:
            await self._client.disconnect()
        except Exception:
            logger.debug("reset disconnect failed", exc_info=True)
        finally:
            self._set_connection_state(False)

    async def _ensure_connected(self) -> None:
        disable_eager_task_factory()
        if self._needs_reconnect:
            self._needs_reconnect = False
            try:
                await self._client.disconnect()
            except Exception:
                logger.debug("forced disconnect failed", exc_info=True)
        if self._client.is_connected():
            self._set_connection_state(True)
            self._secure_session_file()
            return

        last_error: BaseException | None = None
        for attempt in range(1, self.CONNECT_ATTEMPTS + 1):
            try:
                await asyncio.wait_for(
                    self._client.connect(), timeout=self.CONNECT_ATTEMPT_TIMEOUT
                )
                if self._client.is_connected():
                    logger.debug("Telegram connected on attempt %d", attempt)
                    self._secure_session_file()
                    self._set_connection_state(True)
                    return
                raise ConnectionError("Telegram client did not connect")
            except Exception as exc:
                last_error = exc
                self._set_connection_state(False)
                logger.warning(
                    "Telegram connect attempt %d/%d failed: %s",
                    attempt,
                    self.CONNECT_ATTEMPTS,
                    exc,
                )
                try:
                    await self._client.disconnect()
                except Exception:
                    logger.debug("disconnect after failed connect failed", exc_info=True)
                if attempt < self.CONNECT_ATTEMPTS:
                    await asyncio.sleep(1.0)

        assert last_error is not None
        raise TelegramError(self._error(last_error)) from last_error

    async def request_code(self, phone: str) -> None:
        try:
            await self._ensure_connected()
            sent = await self._client.send_code_request(phone)
        except TelegramError:
            raise
        except Exception as exc:
            logger.exception("send_code_request failed")
            raise TelegramError(self._error(exc)) from exc
        self._phone = phone
        self._phone_code_hash = sent.phone_code_hash

    async def sign_in_code(self, code: str) -> None:
        if not self._phone or not self._phone_code_hash:
            raise TelegramError(self._t("error_request_code_first"))
        try:
            await self._ensure_connected()
            await self._client.sign_in(
                phone=self._phone,
                code=code,
                phone_code_hash=self._phone_code_hash,
            )
        except SessionPasswordNeededError as exc:
            raise PasswordNeeded(self._t("error_password_needed")) from exc
        except TelegramError:
            raise
        except Exception as exc:
            logger.exception("sign_in failed")
            raise TelegramError(self._error(exc)) from exc
        await self._load_me()

    async def sign_in_password(self, password: str) -> None:
        try:
            await self._ensure_connected()
            await self._client.sign_in(password=password)
        except TelegramError:
            raise
        except Exception as exc:
            logger.exception("sign_in(password) failed")
            raise TelegramError(self._error(exc)) from exc
        await self._load_me()

    async def get_me(self) -> Me:
        if self._me is None:
            try:
                await self._load_me()
            except TelegramError:
                raise
            except Exception as exc:
                logger.exception("get_me failed")
                raise TelegramError(self._error(exc)) from exc
        if self._me is None:
            raise TelegramError(self._t("error_me_unavailable"))
        return self._me

    async def _load_me(self) -> None:
        raw_me = await self._request(lambda: self._client.get_me())
        self._me = self._map_me(raw_me)

    # --------------------------------------------------------------- dialogs
    async def iter_dialogs(self, limit: int = 100) -> list[Chat]:
        async def fetch() -> tuple[list[Chat], dict[int, Any]]:
            chats: list[Chat] = []
            peers: dict[int, Any] = {}
            async for dialog in self._client.iter_dialogs(limit=limit):
                peers[dialog.id] = dialog.entity
                chats.append(self._map_dialog(dialog))
            return chats, peers

        try:
            chats, peers = await self._request(fetch)
        except TelegramError:
            raise
        except Exception as exc:
            logger.exception("iter_dialogs failed")
            raise TelegramError(self._error(exc)) from exc
        self._peers = peers
        chats.sort(key=lambda chat: chat.sort_key)
        return chats

    async def get_history(
        self, chat_id: int, limit: int = 50, offset_id: int = 0
    ) -> list[Message]:
        peer = await self._resolve_peer(chat_id)
        try:
            raw_messages = await self._request(
                lambda: self._client.get_messages(
                    peer, limit=limit, offset_id=offset_id or 0
                )
            )
        except TelegramError:
            raise
        except Exception as exc:
            logger.exception("get_messages failed")
            raise TelegramError(self._error(exc)) from exc

        sender_cache: dict[int, str] = {}
        result: list[Message] = []
        for raw in reversed(raw_messages):
            sender_name = await self._sender_name(raw, sender_cache)
            result.append(self._map_message(raw, sender_name))
        return result

    async def send_message(self, chat_id: int, text: str) -> Message:
        peer = await self._resolve_peer(chat_id)
        try:
            # Never retry a send automatically: the server may have accepted
            # the message even if the response was lost.
            raw = await self._request(
                lambda: self._client.send_message(peer, text), retry=False
            )
        except TelegramError:
            raise
        except Exception as exc:
            logger.exception("send_message failed")
            raise TelegramError(self._error(exc)) from exc
        return self._map_message(raw, self._me.display_name if self._me else "")

    async def mark_read(self, chat_id: int) -> None:
        try:
            peer = await self._resolve_peer(chat_id)
            await self._request(
                lambda: self._client.send_read_acknowledge(peer), retry=True
            )
        except Exception:
            logger.debug("send_read_acknowledge failed", exc_info=True)

    async def disconnect(self) -> None:
        try:
            await self._client.disconnect()
        except Exception:
            logger.debug("disconnect failed", exc_info=True)
        finally:
            self._set_connection_state(False)

    # -------------------------------------------------------------- internals
    async def _resolve_peer(self, chat_id: int) -> Any:
        peers = getattr(self, "_peers", None)
        if peers is not None:
            peer = peers.get(chat_id)
            if peer is not None:
                return peer
        try:
            peer = await self._request(lambda: self._client.get_entity(chat_id))
        except TelegramError:
            raise
        except Exception as exc:
            logger.exception("get_entity failed for %s", chat_id)
            raise TelegramError(self._error(exc)) from exc
        if peers is None:
            peers = self._peers = {}
        peers[chat_id] = peer
        return peer

    def _register_handler(self) -> None:
        if self._handler_registered:
            return
        self._client.add_event_handler(self._on_new_message, events.NewMessage())
        self._handler_registered = True

    async def _on_new_message(self, event: events.NewMessage.Event) -> None:
        if self._message_handler is None:
            return
        try:
            chat_entity = await event.get_chat()
            sender = await event.get_sender()
            message = self._map_message(
                event.message,
                self._display_name(sender) if sender else "",
            )
            chat = self._map_entity(chat_entity)
            await self._message_handler(Incoming(chat=chat, message=message))
        except Exception:
            logger.exception("new message handler failed")

    async def _sender_name(
        self, raw: Any, cache: dict[int, str]
    ) -> str:
        if raw.out:
            return self._me.display_name if self._me else self._t("you")
        sender_id = getattr(raw, "sender_id", None)
        if sender_id is None:
            return ""
        if sender_id in cache:
            return cache[sender_id]
        names = getattr(self, "_sender_names", None)
        if names is not None and sender_id in names:
            cache[sender_id] = names[sender_id]
            return names[sender_id]
        sender = getattr(raw, "sender", None)
        if sender is None:
            try:
                sender = await raw.get_sender()
            except Exception:
                logger.debug("get_sender failed", exc_info=True)
                sender = None
        name = self._display_name(sender) if sender else ""
        cache[sender_id] = name
        if names is not None and name:
            names[sender_id] = name
        return name

    def _map_dialog(self, dialog: Dialog) -> Chat:
        entity = dialog.entity
        kind = self._chat_kind(entity)
        last = dialog.message
        last_text = ""
        last_service_action: str | None = None
        if last is not None:
            if last.message:
                last_text = truncate(last.message.replace("\n", " "), 80)
            else:
                action = getattr(last, "action", None)
                if action is not None:
                    last_service_action = type(action).__name__
                else:
                    media = self._media_kind(last)
                    if media is not None:
                        last_text = MEDIA_EMOJI[media]

        notify_settings = getattr(getattr(dialog, "dialog", None), "notify_settings", None)
        mute_until = getattr(notify_settings, "mute_until", None)
        muted = bool(
            mute_until and mute_until.timestamp() > datetime.now().timestamp()
        )

        return Chat(
            id=dialog.id,
            title=dialog.name or self._display_name(entity) or "Без названия",
            kind=kind,
            unread=dialog.unread_count or 0,
            last_text=last_text,
            last_date=dialog.date,
            pinned=bool(dialog.pinned),
            muted=muted,
            online=self._is_online(entity),
            username=getattr(entity, "username", None),
            last_service_action=last_service_action,
        )

    def _map_entity(self, entity: Any) -> Chat:
        return Chat(
            id=utils.get_peer_id(entity),
            title=self._display_name(entity) or "Без названия",
            kind=self._chat_kind(entity),
            online=self._is_online(entity),
            username=getattr(entity, "username", None),
        )

    def _map_me(self, raw: Any) -> Me:
        return Me(
            id=raw.id,
            first_name=raw.first_name or "",
            last_name=raw.last_name or "",
            username=raw.username,
            phone=raw.phone,
        )

    def _map_message(self, raw: Any, sender_name: str) -> Message:
        action = getattr(raw, "action", None)
        service = action is not None
        text = raw.message or ""
        service_action = type(action).__name__ if service else None

        reply_to_id = getattr(raw, "reply_to_msg_id", None)
        if reply_to_id is None:
            reply = getattr(raw, "reply_to", None)
            reply_to_id = getattr(reply, "reply_to_msg_id", None)

        return Message(
            id=raw.id,
            text=text,
            out=bool(raw.out),
            date=raw.date or datetime.now().astimezone(),
            sender_name=sender_name,
            sender_id=getattr(raw, "sender_id", None),
            media=self._media_kind(raw),
            edited=getattr(raw, "edit_date", None) is not None,
            reply_to_id=reply_to_id,
            service=service,
            service_action=service_action,
        )

    @staticmethod
    def _media_kind(raw: Any) -> MediaKind | None:
        if getattr(raw, "photo", None):
            return MediaKind.PHOTO
        if getattr(raw, "video", None):
            return MediaKind.VIDEO
        if getattr(raw, "voice", None):
            return MediaKind.VOICE
        if getattr(raw, "audio", None):
            return MediaKind.AUDIO
        if getattr(raw, "sticker", None):
            return MediaKind.STICKER
        if getattr(raw, "document", None):
            return MediaKind.DOCUMENT
        if getattr(raw, "media", None):
            return MediaKind.OTHER
        return None

    @staticmethod
    def _chat_kind(entity: Any) -> ChatKind:
        if isinstance(entity, tl_types.User):
            return ChatKind.BOT if entity.bot else ChatKind.USER
        if isinstance(entity, tl_types.Channel):
            return ChatKind.GROUP if entity.megagroup else ChatKind.CHANNEL
        return ChatKind.GROUP

    @staticmethod
    def _is_online(entity: Any) -> bool:
        status = getattr(entity, "status", None)
        return isinstance(status, tl_types.UserStatusOnline)

    @staticmethod
    def _display_name(entity: Any) -> str:
        if entity is None:
            return ""
        try:
            name = utils.get_display_name(entity)
        except Exception:
            name = ""
        if name:
            return name
        username = getattr(entity, "username", None)
        if username:
            return f"@{username}"
        return str(getattr(entity, "id", ""))
