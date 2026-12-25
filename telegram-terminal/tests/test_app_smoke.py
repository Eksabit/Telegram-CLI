from __future__ import annotations

import asyncio
import json
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from tgcli.app import TgCliApp
from tgcli.config import Config, Settings
from tgcli.messages import IncomingMessage
from tgcli.screens.help import HelpScreen
from tgcli.screens.login import LoginScreen
from tgcli.screens.main import MainScreen
from tgcli.telegram.models import Chat, ChatKind, Incoming, Me, Message
from tgcli.telegram.service import TelegramError


class FakeService:
    def __init__(self) -> None:
        self.me = Me(id=1, first_name="Test", username="tester")
        self.handler = None
        self.sent: list[tuple[int, str]] = []
        self.read: list[int] = []
        self._messages = [
            Message(
                id=1,
                text="hello",
                out=False,
                date=datetime.now(),
                sender_name="Friend",
            )
        ]

    async def connect(self) -> bool:
        return True

    async def get_me(self) -> Me:
        return self.me

    async def iter_dialogs(self, limit: int = 100) -> list[Chat]:
        return [
            Chat(
                id=10,
                title="Friend",
                kind=ChatKind.USER,
                last_text="hello",
                last_date=datetime.now(),
                online=True,
            )
        ]

    async def get_history(
        self, chat_id: int, limit: int = 50, offset_id: int = 0
    ) -> list[Message]:
        return list(self._messages)

    async def send_message(self, chat_id: int, text: str) -> Message:
        self.sent.append((chat_id, text))
        message = Message(
            id=self._messages[-1].id + 1,
            text=text,
            out=True,
            date=datetime.now(),
            sender_name="Test",
        )
        self._messages.append(message)
        return message

    async def mark_read(self, chat_id: int) -> None:
        self.read.append(chat_id)

    async def disconnect(self) -> None:
        return None

    def set_message_handler(self, handler) -> None:
        self.handler = handler


class SlowConnectService(FakeService):
    """Service whose initial connection stalls until released."""

    def __init__(self) -> None:
        super().__init__()
        self.connect_started = asyncio.Event()
        self.connect_release = asyncio.Event()
        self.requested: list[str] = []

    async def connect(self) -> bool:
        self.connect_started.set()
        await self.connect_release.wait()
        return False

    async def request_code(self, phone: str) -> None:
        self.requested.append(phone)


class BrokenConnectService(FakeService):
    """Service that fails with an unexpected (non-Telegram) exception."""

    async def connect(self) -> bool:
        raise RuntimeError("boom")


class FlakyConnectService(FakeService):
    """Fails the first connection, then succeeds on the next attempt."""

    def __init__(self) -> None:
        super().__init__()
        self.attempts = 0

    async def connect(self) -> bool:
        self.attempts += 1
        if self.attempts == 1:
            raise TelegramError("temporary network failure")
        return True


class SlowRequestService(SlowConnectService):
    """Service whose request_code never answers."""

    async def request_code(self, phone: str) -> None:
        self.requested.append(phone)
        await asyncio.sleep(10)


class SlowHistoryService(FakeService):
    """Service that stalls get_history so live updates can race with it."""

    def __init__(self) -> None:
        super().__init__()
        self.history_started = asyncio.Event()
        self.history_release = asyncio.Event()

    async def get_history(
        self, chat_id: int, limit: int = 50, offset_id: int = 0
    ) -> list[Message]:
        self.history_started.set()
        await self.history_release.wait()
        return list(self._messages)


@pytest.mark.asyncio
async def test_live_message_during_history_load_is_kept(tmp_path: Path) -> None:
    config = Config(
        api_id=1,
        api_hash="x",
        session_path=tmp_path / "session.session",
        env_path=tmp_path / ".env",
        settings=Settings(),
        settings_path=tmp_path / "settings.json",
        log_dir=tmp_path / "logs",
        project_root=tmp_path,
    )
    service = SlowHistoryService()
    app = TgCliApp(config=config, service=service)

    async with app.run_test(size=(120, 40)) as pilot:
        for _ in range(50):
            await pilot.pause()
            if service.history_started.is_set():
                break

        assert service.history_started.is_set()

        live = Message(
            id=99,
            text="arrived during load",
            out=False,
            date=datetime.now(),
            sender_name="Friend",
        )
        app.post_message(
            IncomingMessage(
                Incoming(chat=Chat(10, "Friend", ChatKind.USER), message=live)
            )
        )
        for _ in range(20):
            await pilot.pause()
        assert any(message.id == 99 for message in app.screen.chat_view.history)

        service.history_release.set()
        for _ in range(50):
            await pilot.pause()
            if len(app.screen.chat_view.history) >= 2:
                break

        texts = [message.text for message in app.screen.chat_view.history]
        assert texts == ["hello", "arrived during load"]


@pytest.mark.asyncio
async def test_app_boots_selects_chat_and_sends(tmp_path: Path) -> None:
    config = Config(
        api_id=1,
        api_hash="x",
        session_path=tmp_path / "session.session",
        env_path=tmp_path / ".env",
        settings=Settings(),
        settings_path=tmp_path / "settings.json",
        log_dir=tmp_path / "logs",
        project_root=tmp_path,
    )
    service = FakeService()
    app = TgCliApp(config=config, service=service)

    async with app.run_test(size=(120, 40)) as pilot:
        for _ in range(50):
            await pilot.pause()
            if isinstance(app.screen, MainScreen) and app.screen.chat_view.history:
                break

        assert isinstance(app.screen, MainScreen)
        screen = app.screen
        assert screen._current_chat is not None
        assert screen._current_chat.id == 10
        assert len(screen.chat_view.history) == 1
        assert service.read == [10]
        # The active chat is highlighted in the list, even before it gets focus.
        assert screen.sidebar.list_view.index == 0
        assert screen.sidebar.list_view.children[0].has_class("active")

        screen.composer.set_text("hello from test")
        await pilot.pause()
        await pilot.press("enter")
        for _ in range(50):
            await pilot.pause()
            if service.sent:
                break

        assert service.sent == [(10, "hello from test")]
        assert len(screen.chat_view.history) == 2

        screen.composer.set_text("line1")
        await pilot.pause()
        await pilot.press("shift+enter")
        await pilot.press("l", "i", "n", "e", "2")
        await pilot.pause()
        assert screen.composer.input.text == "line1\nline2"

        await pilot.press("enter")
        for _ in range(50):
            await pilot.pause()
            if len(service.sent) == 2:
                break

        assert service.sent[-1] == (10, "line1\nline2")
        assert len(screen.chat_view.history) == 3


@pytest.mark.asyncio
async def test_live_message_updates_current_chat_and_sidebar(tmp_path: Path) -> None:
    config = Config(
        api_id=1,
        api_hash="x",
        session_path=tmp_path / "session.session",
        env_path=tmp_path / ".env",
        settings=Settings(),
        settings_path=tmp_path / "settings.json",
        log_dir=tmp_path / "logs",
        project_root=tmp_path,
    )
    app = TgCliApp(config=config, service=FakeService())

    async with app.run_test(size=(120, 40)) as pilot:
        for _ in range(50):
            await pilot.pause()
            if isinstance(app.screen, MainScreen) and app.screen.chat_view.history:
                break

        screen = app.screen
        assert isinstance(screen, MainScreen)

        live = Message(
            id=99,
            text="live!",
            out=False,
            date=datetime.now(),
            sender_name="Friend",
        )
        app.post_message(
            IncomingMessage(
                Incoming(chat=Chat(10, "Friend", ChatKind.USER), message=live)
            )
        )
        for _ in range(50):
            await pilot.pause()
            if len(screen.chat_view.history) == 2:
                break

        assert [message.text for message in screen.chat_view.history] == [
            "hello",
            "live!",
        ]

        # The same message may also arrive as a live update after send_message.
        app.post_message(
            IncomingMessage(
                Incoming(chat=Chat(10, "Friend", ChatKind.USER), message=live)
            )
        )
        for _ in range(20):
            await pilot.pause()
        assert [message.text for message in screen.chat_view.history] == [
            "hello",
            "live!",
        ]

        other = Message(
            id=100,
            text="other chat",
            out=False,
            date=datetime.now(),
            sender_name="Other",
        )
        app.post_message(
            IncomingMessage(
                Incoming(chat=Chat(11, "Other", ChatKind.USER), message=other)
            )
        )
        for _ in range(50):
            await pilot.pause()
            if any(chat.id == 11 for chat in screen.sidebar._all_chats):
                break

        chats = {chat.id: chat for chat in screen.sidebar._all_chats}
        assert chats[10].unread == 0
        assert chats[11].unread == 1
        assert chats[11].last_text == "other chat"

        # Live updates must still reach the main screen while a modal is open.
        app.action_help()
        await pilot.pause()
        assert isinstance(app.screen, HelpScreen)

        while_help = Message(
            id=101,
            text="while help",
            out=False,
            date=datetime.now(),
            sender_name="Friend",
        )
        app.post_message(
            IncomingMessage(
                Incoming(chat=Chat(10, "Friend", ChatKind.USER), message=while_help)
            )
        )
        for _ in range(50):
            await pilot.pause()
            if len(screen.chat_view.history) == 3:
                break

        assert screen.chat_view.history[-1].text == "while help"
        await pilot.press("escape")
        await pilot.pause()
        assert isinstance(app.screen, MainScreen)


def _login_config(tmp_path: Path) -> Config:
    return Config(
        api_id=1,
        api_hash="x",
        session_path=tmp_path / "session.session",
        env_path=tmp_path / ".env",
        settings=Settings(),
        settings_path=tmp_path / "settings.json",
        log_dir=tmp_path / "logs",
        project_root=tmp_path,
    )


@pytest.mark.asyncio
async def test_theme_change_is_persisted(tmp_path: Path) -> None:
    config = _login_config(tmp_path)
    app = TgCliApp(config=config, service=FakeService())

    async with app.run_test(size=(120, 40)) as pilot:
        for _ in range(50):
            await pilot.pause()
            if isinstance(app.screen, MainScreen):
                break

        assert app.theme == "tg-classic"
        app.theme = "tg-midnight"
        for _ in range(20):
            await pilot.pause()

        assert app.theme == "tg-midnight"
        assert config.settings.theme == "tg-midnight"

    saved = json.loads(config.settings_path.read_text(encoding="utf-8"))
    assert saved["theme"] == "tg-midnight"


@pytest.mark.asyncio
async def test_saved_theme_is_applied_on_start(tmp_path: Path) -> None:
    config = _login_config(tmp_path)
    config.settings.theme = "tg-amber"
    app = TgCliApp(config=config, service=FakeService())

    async with app.run_test(size=(120, 40)) as pilot:
        for _ in range(50):
            await pilot.pause()
            if isinstance(app.screen, MainScreen):
                break

        assert app.theme == "tg-amber"


@pytest.mark.asyncio
async def test_builtin_theme_recolors_tui(tmp_path: Path) -> None:
    config = _login_config(tmp_path)
    app = TgCliApp(config=config, service=FakeService())

    async with app.run_test(size=(120, 40)) as pilot:
        for _ in range(50):
            await pilot.pause()
            if isinstance(app.screen, MainScreen):
                break

        app.theme = "nord"
        for _ in range(20):
            await pilot.pause()

        nord = app.get_theme("nord")
        assert nord is not None
        assert app.theme_variables["tui-panel"] == nord.background
        assert app.theme_variables["tui-frame"] == nord.primary


@pytest.mark.asyncio
async def test_login_f5_retries_connection(tmp_path: Path) -> None:
    service = FlakyConnectService()
    app = TgCliApp(config=_login_config(tmp_path), service=service)

    async with app.run_test(size=(120, 40)) as pilot:
        for _ in range(50):
            await pilot.pause()
            if isinstance(app.screen, LoginScreen) and app.screen._state == "phone":
                break

        assert isinstance(app.screen, LoginScreen)
        assert service.attempts == 1

        await pilot.press("f5")
        for _ in range(50):
            await pilot.pause()
            if isinstance(app.screen, MainScreen):
                break

        assert service.attempts == 2
        assert isinstance(app.screen, MainScreen)


@pytest.mark.asyncio
async def test_login_accepts_phone_while_connecting(tmp_path: Path) -> None:
    service = SlowConnectService()
    app = TgCliApp(config=_login_config(tmp_path), service=service)

    async with app.run_test(size=(120, 40)) as pilot:
        for _ in range(50):
            await pilot.pause()
            if service.connect_started.is_set():
                break

        assert service.connect_started.is_set()
        assert isinstance(app.screen, LoginScreen)
        input_widget = app.screen.query_one("#login-input")
        assert input_widget.disabled is False
        assert input_widget.has_focus

        await pilot.press("+", "7", "9", "9", "9")
        assert input_widget.value == "+7999"

        service.connect_release.set()
        for _ in range(50):
            await pilot.pause()
            if app.screen._state == "phone":
                break

        assert app.screen._state == "phone"
        # Anything typed during the connection attempt must not be lost.
        assert input_widget.value == "+7999"
        assert input_widget.has_focus


@pytest.mark.asyncio
async def test_login_unexpected_connect_error_enables_input(tmp_path: Path) -> None:
    app = TgCliApp(config=_login_config(tmp_path), service=BrokenConnectService())

    async with app.run_test(size=(120, 40)) as pilot:
        for _ in range(50):
            await pilot.pause()
            if app.screen._state == "phone":
                break

        assert app.screen._state == "phone"
        input_widget = app.screen.query_one("#login-input")
        assert input_widget.disabled is False
        assert input_widget.has_focus
        status = app.screen.query_one("#login-status").render()
        assert "Не удалось подключиться" in str(status)

        await pilot.press("1", "2", "3")
        assert input_widget.value == "123"


@pytest.mark.asyncio
async def test_login_timeout_enables_input(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(LoginScreen, "CONNECT_TIMEOUT", 0.05)
    service = SlowConnectService()
    app = TgCliApp(config=_login_config(tmp_path), service=service)

    async with app.run_test(size=(120, 40)) as pilot:
        for _ in range(100):
            await pilot.pause()
            if app.screen._state == "phone":
                break

        assert app.screen._state == "phone"
        input_widget = app.screen.query_one("#login-input")
        assert input_widget.disabled is False
        assert input_widget.has_focus


@pytest.mark.asyncio
async def test_login_code_step_clears_and_focuses_input(tmp_path: Path) -> None:
    service = SlowConnectService()
    app = TgCliApp(config=_login_config(tmp_path), service=service)

    async with app.run_test(size=(120, 40)) as pilot:
        for _ in range(50):
            await pilot.pause()
            if service.connect_started.is_set():
                break
        service.connect_release.set()
        for _ in range(50):
            await pilot.pause()
            if app.screen._state == "phone":
                break

        await pilot.press("+", "7", "9", "9", "9")
        await pilot.press("enter")
        for _ in range(50):
            await pilot.pause()
            if app.screen._state == "code":
                break

        assert app.screen._state == "code"
        assert service.requested == ["+7999"]
        input_widget = app.screen.query_one("#login-input")
        assert input_widget.value == ""
        assert input_widget.has_focus


@pytest.mark.asyncio
async def test_login_request_timeout_enables_input(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(LoginScreen, "REQUEST_TIMEOUT", 0.05)
    service = SlowRequestService()
    app = TgCliApp(config=_login_config(tmp_path), service=service)

    async with app.run_test(size=(120, 40)) as pilot:
        for _ in range(50):
            await pilot.pause()
            if service.connect_started.is_set():
                break
        service.connect_release.set()
        for _ in range(50):
            await pilot.pause()
            if app.screen._state == "phone":
                break

        await pilot.press("+", "7", "9", "9", "9")
        await pilot.press("enter")
        for _ in range(50):
            await pilot.pause()
            if not app.screen._busy:
                break

        assert app.screen._state == "phone"
        input_widget = app.screen.query_one("#login-input")
        assert input_widget.disabled is False
        assert input_widget.has_focus
        status = app.screen.query_one("#login-status").render()
        assert "не отвечает" in str(status)


class MultiChatService(FakeService):
    def __init__(self) -> None:
        super().__init__()
        now = datetime.now()
        self._chats = [
            Chat(
                id=10,
                title="Alpha",
                kind=ChatKind.USER,
                last_text="hello",
                last_date=now,
                online=True,
            ),
            Chat(
                id=11,
                title="Beta",
                kind=ChatKind.USER,
                last_text="beta",
                last_date=now - timedelta(seconds=10),
            ),
            Chat(
                id=12,
                title="Gamma",
                kind=ChatKind.USER,
                last_text="gamma",
                last_date=now - timedelta(seconds=20),
            ),
        ]

    async def iter_dialogs(self, limit: int = 100) -> list[Chat]:
        return list(self._chats)

    async def get_history(
        self, chat_id: int, limit: int = 50, offset_id: int = 0
    ) -> list[Message]:
        if chat_id == 10:
            return list(self._messages)
        return []


class ConnectionAwareService(MultiChatService):
    def __init__(self) -> None:
        super().__init__()
        self.connection_handler = None

    def set_connection_handler(self, handler) -> None:
        self.connection_handler = handler

    def is_connected(self) -> bool:
        return True


class FailingSendService(FakeService):
    def __init__(self) -> None:
        super().__init__()
        self.send_attempts = 0

    async def send_message(self, chat_id: int, text: str) -> Message:
        self.send_attempts += 1
        raise TelegramError("send failed")


class OrderedSendService(MultiChatService):
    def __init__(self) -> None:
        super().__init__()
        self.order: list[str] = []

    async def send_message(self, chat_id: int, text: str) -> Message:
        if text == "first":
            await asyncio.sleep(0.05)
        self.order.append(text)
        return Message(
            id=100 + len(self.order),
            text=text,
            out=True,
            date=datetime.now(),
            sender_name="Test",
        )


class RetryInCodeService(FakeService):
    def __init__(self) -> None:
        super().__init__()
        self.connect_calls = 0
        self.resets = 0

    async def connect(self) -> bool:
        self.connect_calls += 1
        return self.connect_calls > 1

    async def request_code(self, phone: str) -> None:
        self.phone = phone

    async def reset_connection(self) -> None:
        self.resets += 1


async def _boot_main(app, pilot) -> MainScreen:
    for _ in range(80):
        await pilot.pause()
        if (
            isinstance(app.screen, MainScreen)
            and app.screen._current_chat is not None
            and app.screen.chat_view.history
        ):
            return app.screen
    raise AssertionError("main screen did not load in time")


@pytest.mark.asyncio
async def test_decorative_menu_is_removed(tmp_path: Path) -> None:
    app = TgCliApp(config=_login_config(tmp_path), service=FakeService())
    async with app.run_test(size=(120, 40)) as pilot:
        screen = await _boot_main(app, pilot)
        assert len(screen.query("#menu-bar")) == 0
        assert not screen.query("MenuBar")


@pytest.mark.asyncio
async def test_sidebar_jk_navigation_and_drafts_per_chat(tmp_path: Path) -> None:
    app = TgCliApp(config=_login_config(tmp_path), service=MultiChatService())
    async with app.run_test(size=(120, 40)) as pilot:
        screen = await _boot_main(app, pilot)
        assert screen._current_chat is not None
        assert screen._current_chat.id == 10
        item10 = screen.sidebar._items[10]

        screen.composer.set_text("alpha draft")
        await pilot.pause()

        await pilot.press("f2")
        await pilot.pause()
        assert screen.sidebar.list_view.has_focus
        await pilot.press("j")
        await pilot.pause()
        assert screen.sidebar.list_view.index == 1
        await pilot.press("enter")
        for _ in range(80):
            await pilot.pause()
            if screen._current_chat is not None and screen._current_chat.id == 11:
                break
        assert screen._current_chat is not None
        assert screen._current_chat.id == 11
        assert screen.composer.text == ""

        screen.composer.set_text("beta draft")
        await pilot.pause()
        await pilot.press("f2")
        await pilot.pause()
        await pilot.press("k")
        await pilot.pause()
        assert screen.sidebar.list_view.index == 0
        await pilot.press("enter")
        for _ in range(80):
            await pilot.pause()
            if screen._current_chat is not None and screen._current_chat.id == 10:
                break
        assert screen._current_chat is not None
        assert screen._current_chat.id == 10
        assert screen.composer.text == "alpha draft"
        assert screen.sidebar._items[10] is item10


@pytest.mark.asyncio
async def test_sidebar_search_is_debounced_and_reuses_rows(tmp_path: Path) -> None:
    app = TgCliApp(config=_login_config(tmp_path), service=MultiChatService())
    async with app.run_test(size=(120, 40)) as pilot:
        screen = await _boot_main(app, pilot)
        item11 = screen.sidebar._items[11]
        search = screen.sidebar.search_input
        search.focus()
        await pilot.pause()
        await pilot.press("b", "e", "t", "a")
        assert search.value == "beta"
        await asyncio.sleep(0.2)
        await pilot.pause()
        assert [chat.id for chat in screen.sidebar._visible_chats] == [11]
        assert screen.sidebar._items[11] is item11
        assert screen.sidebar._items.keys() == {11}


@pytest.mark.asyncio
async def test_connection_state_updates_status_bar(tmp_path: Path) -> None:
    service = ConnectionAwareService()
    app = TgCliApp(config=_login_config(tmp_path), service=service)
    async with app.run_test(size=(120, 40)) as pilot:
        screen = await _boot_main(app, pilot)
        assert service.connection_handler is not None
        service.connection_handler(False)
        for _ in range(30):
            await pilot.pause()
            if screen.status_bar._connected is False:
                break
        assert screen.status_bar._connected is False
        service.connection_handler(True)
        for _ in range(30):
            await pilot.pause()
            if screen.status_bar._connected is True:
                break
        assert screen.status_bar._connected is True


@pytest.mark.asyncio
async def test_failed_send_restores_composer_text(tmp_path: Path) -> None:
    service = FailingSendService()
    app = TgCliApp(config=_login_config(tmp_path), service=service)
    async with app.run_test(size=(120, 40)) as pilot:
        screen = await _boot_main(app, pilot)
        screen.composer.set_text("will fail")
        await pilot.pause()
        await pilot.press("enter")
        for _ in range(80):
            await pilot.pause()
            if service.send_attempts and screen.composer.text == "will fail":
                break
        assert service.send_attempts == 1
        assert screen.composer.text == "will fail"
        assert len(screen.chat_view.history) == 1


@pytest.mark.asyncio
async def test_queued_sends_keep_order(tmp_path: Path) -> None:
    service = OrderedSendService()
    app = TgCliApp(config=_login_config(tmp_path), service=service)
    async with app.run_test(size=(120, 40)) as pilot:
        screen = await _boot_main(app, pilot)
        screen.composer.set_text("first")
        await pilot.pause()
        await pilot.press("enter")
        await pilot.pause()
        screen.composer.set_text("second")
        await pilot.pause()
        await pilot.press("enter")
        for _ in range(80):
            await pilot.pause()
            if len(service.order) == 2:
                break
        assert service.order == ["first", "second"]


@pytest.mark.asyncio
async def test_prepend_deduplicates_and_merges_date_separator(tmp_path: Path) -> None:
    app = TgCliApp(config=_login_config(tmp_path), service=FakeService())
    async with app.run_test(size=(120, 40)) as pilot:
        screen = await _boot_main(app, pilot)
        view = screen.chat_view
        chat = screen._current_chat
        assert chat is not None
        existing = view.history[0]
        older = Message(
            id=0,
            text="older",
            out=False,
            date=existing.date,
            sender_name="Friend",
        )
        duplicate = Message(
            id=1,
            text="duplicate",
            out=False,
            date=existing.date,
            sender_name="Friend",
        )
        await view.prepend_messages([older, duplicate], True, chat.id)
        await pilot.pause()
        assert [message.id for message in view.history] == [0, 1]
        assert [message.text for message in view.history] == ["older", "hello"]
        separators = [
            child
            for child in view.scroll.children
            if child.has_class("date-separator")
        ]
        assert len(separators) == 1


@pytest.mark.asyncio
async def test_login_f5_reconnects_in_code_step(tmp_path: Path) -> None:
    service = RetryInCodeService()
    app = TgCliApp(config=_login_config(tmp_path), service=service)
    async with app.run_test(size=(120, 40)) as pilot:
        for _ in range(80):
            await pilot.pause()
            if isinstance(app.screen, LoginScreen) and app.screen._state == "phone":
                break
        assert isinstance(app.screen, LoginScreen)
        await pilot.press("1", "2", "3")
        await pilot.press("enter")
        for _ in range(80):
            await pilot.pause()
            if app.screen._state == "code":
                break
        assert app.screen._state == "code"
        await pilot.press("f5")
        for _ in range(80):
            await pilot.pause()
            if isinstance(app.screen, MainScreen):
                break
        assert isinstance(app.screen, MainScreen)
        assert service.connect_calls == 2
        assert service.resets == 1
