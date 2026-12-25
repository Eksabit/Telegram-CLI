from __future__ import annotations

import asyncio
from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest

from telethon.tl import types

from tgcli.i18n import I18N
from tgcli.telegram.models import ChatKind, MediaKind
from tgcli.telegram.service import TelegramService


def make_service() -> TelegramService:
    # Mapping helpers don't touch the Telethon client, so skip __init__.
    return TelegramService.__new__(TelegramService)


def raw_message(**overrides):
    base = {
        "action": None,
        "message": "",
        "reply_to_msg_id": None,
        "reply_to": None,
        "id": 1,
        "out": False,
        "date": datetime(2026, 1, 2, 3, 4),
        "sender_id": 7,
        "edit_date": None,
        "photo": None,
        "video": None,
        "voice": None,
        "audio": None,
        "sticker": None,
        "document": None,
        "media": None,
    }
    base.update(overrides)
    return SimpleNamespace(**base)


def test_chat_kind_detection() -> None:
    service = make_service()
    assert service._chat_kind(types.User(id=1, first_name="Ann")) is ChatKind.USER
    assert service._chat_kind(types.User(id=2, first_name="Bot", bot=True)) is ChatKind.BOT
    assert (
        service._chat_kind(
            types.Channel(id=3, title="G", megagroup=True, photo=None, date=None)
        )
        is ChatKind.GROUP
    )
    assert (
        service._chat_kind(
            types.Channel(id=4, title="C", megagroup=False, photo=None, date=None)
        )
        is ChatKind.CHANNEL
    )


def test_media_kind_detection() -> None:
    service = make_service()
    assert service._media_kind(raw_message(photo=object())) is MediaKind.PHOTO
    assert service._media_kind(raw_message(voice=object())) is MediaKind.VOICE
    assert service._media_kind(raw_message(document=object())) is MediaKind.DOCUMENT
    assert service._media_kind(raw_message(media=object())) is MediaKind.OTHER
    assert service._media_kind(raw_message()) is None


def test_map_dialog() -> None:
    service = make_service()
    entity = types.User(id=7, first_name="Ann", last_name="Lee")
    last = raw_message(message="hi\nthere")
    dialog = SimpleNamespace(
        id=7,
        entity=entity,
        name="Ann Lee",
        message=last,
        unread_count=2,
        date=datetime(2026, 1, 2, 3, 4),
        pinned=True,
        dialog=SimpleNamespace(
            notify_settings=SimpleNamespace(
                mute_until=datetime.now() + timedelta(days=1)
            )
        ),
    )

    chat = service._map_dialog(dialog)

    assert chat.id == 7
    assert chat.title == "Ann Lee"
    assert chat.kind is ChatKind.USER
    assert chat.unread == 2
    assert chat.last_text == "hi there"
    assert chat.pinned is True
    assert chat.muted is True


def test_map_dialog_service_preview() -> None:
    service = make_service()
    entity = types.User(id=7, first_name="Ann")
    dialog = SimpleNamespace(
        id=7,
        entity=entity,
        name="Ann",
        message=raw_message(action=types.MessageActionPinMessage()),
        unread_count=0,
        date=datetime(2026, 1, 2, 3, 4),
        pinned=False,
        dialog=SimpleNamespace(notify_settings=None),
    )

    chat = service._map_dialog(dialog)

    assert chat.last_text == ""
    assert chat.last_service_action == "MessageActionPinMessage"


def test_map_message_marks_service_and_edit() -> None:
    service = make_service()
    raw = raw_message(
        action=types.MessageActionPinMessage(),
        edit_date=datetime(2026, 1, 2, 3, 5),
    )

    message = service._map_message(raw, "Ann")

    assert message.service is True
    assert message.edited is True
    assert message.service_action == "MessageActionPinMessage"
    assert message.service_label(I18N("ru")) == "закрепил(а) сообщение"
    assert message.service_label(I18N("en")) == "pinned a message"
    assert message.sender_name == "Ann"


def test_map_me() -> None:
    service = make_service()
    me = service._map_me(
        SimpleNamespace(
            id=1,
            first_name="Test",
            last_name="User",
            username="tester",
            phone="+10000000000",
        )
    )

    assert me.display_name == "Test User"
    assert me.username == "tester"


class FakeClient:
    def __init__(self) -> None:
        self.connected = True
        self.calls: list[str] = []

    def is_connected(self) -> bool:
        return self.connected

    async def connect(self) -> None:
        self.calls.append("connect")
        self.connected = True

    async def disconnect(self) -> None:
        self.calls.append("disconnect")
        self.connected = False


@pytest.mark.asyncio
async def test_ensure_connected_resets_half_connected_client() -> None:
    service = make_service()
    client = FakeClient()
    service._client = client
    service._needs_reconnect = True

    await service._ensure_connected()

    assert client.calls == ["disconnect", "connect"]
    assert service._needs_reconnect is False


class FlakyClient(FakeClient):
    """Fails the first connect attempt, then succeeds."""

    def __init__(self) -> None:
        super().__init__()
        self.connected = False
        self.attempts = 0

    async def connect(self) -> None:
        self.calls.append("connect")
        self.attempts += 1
        if self.attempts == 1:
            raise ConnectionError("temporary network failure")
        self.connected = True


@pytest.mark.asyncio
async def test_ensure_connected_retries_transient_failure() -> None:
    service = make_service()
    client = FlakyClient()
    service._client = client
    service._needs_reconnect = False

    await service._ensure_connected()

    assert client.attempts == 2
    assert client.connected is True


class EagerSensitiveClient(FakeClient):
    """Mimics Telethon: starts its loops before flipping the connected flag."""

    def __init__(self) -> None:
        super().__init__()
        self.connected = False
        self.loops: list[asyncio.Task] = []
        self._stop = asyncio.Event()

    async def connect(self) -> None:
        self.calls.append("connect")

        async def send_loop() -> None:
            # Telethon's MTProtoSender creates this task inside ``_connect``
            # and only then sets ``_user_connected = True``. An eager task
            # factory starts it too early, so it sees "not connected" and exits.
            if not self.connected:
                return
            await self._stop.wait()

        self.loops.append(asyncio.create_task(send_loop()))
        self.connected = True

    async def is_user_authorized(self) -> bool:
        return True

    async def get_me(self) -> SimpleNamespace:
        return SimpleNamespace(
            id=1, first_name="Ann", last_name="", username="ann", phone=None
        )

    def add_event_handler(self, *args, **kwargs) -> None:
        pass


@pytest.mark.asyncio
async def test_disable_eager_task_factory_clears_wrapped_factory() -> None:
    from tgcli.telegram.service import disable_eager_task_factory

    loop = asyncio.get_running_loop()

    def wrapped_factory(loop_, coro, context=None):
        return asyncio.Task(coro, loop=loop_, context=context)

    loop.set_task_factory(wrapped_factory)
    try:
        disable_eager_task_factory()
        assert loop.get_task_factory() is None
    finally:
        loop.set_task_factory(None)


@pytest.mark.asyncio
async def test_connect_works_with_eager_task_factory() -> None:
    eager = getattr(asyncio, "eager_task_factory", None)
    if eager is None:
        pytest.skip("eager_task_factory requires Python 3.12+")

    loop = asyncio.get_running_loop()
    client = EagerSensitiveClient()
    service = make_service()
    service._client = client
    service._handler_registered = True
    service._message_handler = None
    service._needs_reconnect = False
    service._me = None
    service._peers = {}
    service._phone = None
    service._phone_code_hash = None

    # Textual enables this factory for the app's event loop.
    loop.set_task_factory(eager)
    try:
        assert await service.connect() is True
        assert loop.get_task_factory() is None
        assert len(client.loops) == 1
        assert client.loops[0].done() is False
    finally:
        for task in client.loops:
            task.cancel()
        loop.set_task_factory(None)


def test_friendly_error_for_connection_problems() -> None:
    from tgcli.telegram.service import _friendly_error

    text = _friendly_error(ConnectionError("Cannot send requests while disconnected"))
    assert "Нет соединения с Telegram" in text
    english = _friendly_error(
        ConnectionError("Cannot send requests while disconnected"), language="en"
    )
    assert "No connection to Telegram" in english


@pytest.mark.asyncio
async def test_connection_handler_tracks_connect_and_reset() -> None:
    service = make_service()
    client = FakeClient()
    service._client = client
    service._needs_reconnect = False
    service._connection_state = None
    states: list[bool] = []
    service.set_connection_handler(states.append)

    await service._ensure_connected()
    await service.reset_connection()

    assert states == [True, False]
    assert client.calls == ["disconnect"]


@pytest.mark.asyncio
async def test_request_retries_network_error_once() -> None:
    service = make_service()
    attempts = 0
    resets = 0
    service._connection_state = None

    async def fake_ensure() -> None:
        return None

    async def fake_reset() -> None:
        nonlocal resets
        resets += 1

    def action():
        nonlocal attempts
        attempts += 1

        async def run() -> str:
            if attempts == 1:
                raise ConnectionError("connection lost")
            return "ok"

        return run()

    service._ensure_connected = fake_ensure
    service.reset_connection = fake_reset

    assert await service._request(action) == "ok"
    assert attempts == 2
    assert resets == 1


@pytest.mark.asyncio
async def test_request_does_not_retry_non_idempotent_action() -> None:
    service = make_service()
    attempts = 0
    resets = 0
    service._connection_state = None

    async def fake_ensure() -> None:
        return None

    async def fake_reset() -> None:
        nonlocal resets
        resets += 1

    def action():
        nonlocal attempts
        attempts += 1

        async def run() -> str:
            raise ConnectionError("response lost")

        return run()

    service._ensure_connected = fake_ensure
    service.reset_connection = fake_reset

    with pytest.raises(ConnectionError):
        await service._request(action, retry=False)
    assert attempts == 1
    assert resets == 0


def test_secure_session_file_permissions(tmp_path) -> None:
    import os
    import stat

    service = make_service()
    session = tmp_path / "account.session"
    session.write_text("data", encoding="utf-8")
    os.chmod(session, 0o644)
    service.config = SimpleNamespace(session_path=session)

    service._secure_session_file()

    assert stat.S_IMODE(session.stat().st_mode) == 0o600
