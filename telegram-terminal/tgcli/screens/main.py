from __future__ import annotations

from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.screen import Screen

from ..messages import IncomingMessage
from ..telegram.models import Chat, Incoming, truncate
from ..telegram.service import TelegramError
from ..widgets import (
    ChatView,
    Composer,
    KeyBar,
    MenuBar,
    Sidebar,
    StatusBar,
)


class MainScreen(Screen):
    """Main two-pane Telegram screen."""

    BINDINGS = [
        Binding("f2", "focus_chats", "Чаты", show=False),
        Binding("f3", "focus_input", "Ввод", show=False),
        Binding("f5", "reload_dialogs", "Обновить чаты", show=False),
        Binding("f6", "focus_search", "Поиск", show=False),
        Binding("ctrl+r", "reload_dialogs", "Обновить чаты", show=False),
        Binding("ctrl+f", "focus_search", "Поиск", show=False),
    ]

    def __init__(self) -> None:
        super().__init__()
        self._current_chat: Chat | None = None
        self._oldest_id: int | None = None
        self._has_more = True

    @property
    def t(self):
        return self.app.i18n

    @property
    def sidebar(self) -> Sidebar:
        return self.query_one("#sidebar", Sidebar)

    @property
    def chat_view(self) -> ChatView:
        return self.query_one("#chat-view", ChatView)

    @property
    def composer(self) -> Composer:
        return self.query_one("#composer", Composer)

    @property
    def status_bar(self) -> StatusBar:
        return self.query_one("#status-bar", StatusBar)

    @property
    def menu_bar(self) -> MenuBar:
        return self.query_one("#menu-bar", MenuBar)

    @property
    def chat_panel(self) -> Vertical:
        return self.query_one("#chat-panel", Vertical)

    def compose(self) -> ComposeResult:
        t = self.app.i18n
        with Vertical(id="main"):
            yield MenuBar(t, id="menu-bar")
            with Horizontal(id="body"):
                yield Sidebar(t, id="sidebar")
                with Vertical(id="chat-panel"):
                    yield ChatView(t, id="chat-view")
                    yield Composer(t, id="composer")
            yield StatusBar(t, id="status-bar")
            yield KeyBar(
                [
                    ("F1", t("help_title")),
                    ("F2", t("chats")),
                    ("F3", t("panel_input")),
                    ("F5", t("reload")),
                    ("F6", t("key_search")),
                    ("F10", t("quit")),
                ],
                id="keybar",
            )

    def on_mount(self) -> None:
        self.chat_panel.border_title = f" {self.t('panel_messages')} "
        self.app.service.set_message_handler(self._service_message)
        self._refresh_status()
        self.run_worker(self._load_dialogs(), group="dialogs", exclusive=True)

    async def _service_message(self, incoming: Incoming) -> None:
        self.app.post_message(IncomingMessage(incoming))

    def handle_incoming(self, incoming: Incoming) -> None:
        self.run_worker(self._apply_incoming(incoming), group="incoming")

    async def _load_dialogs(self) -> None:
        self.status_bar.update_status(
            user=self._user_name(),
            hint=self.t("loading_chats"),
        )
        try:
            chats = await self.app.service.iter_dialogs(limit=100)
        except TelegramError as exc:
            self.app.notify(str(exc), title=self.t("error"), severity="error")
            self.status_bar.update_status(user=self._user_name())
            return

        await self.sidebar.set_chats(chats)
        if not chats:
            self.status_bar.update_status(user=self._user_name(), hint=self.t("no_chats"))
            return

        target = self.app.config.settings.last_chat_id
        selected = await self.sidebar.select_chat_by_id(target)
        if not selected:
            await self.sidebar.select_first()
        self._refresh_status()

    async def on_sidebar_chat_selected(self, event: Sidebar.ChatSelected) -> None:
        self.run_worker(self._open_chat(event.chat), group="chat", exclusive=True)

    async def _open_chat(self, chat: Chat) -> None:
        self._current_chat = chat
        self._oldest_id = None
        self._has_more = True

        self.app.sub_title = chat.title
        self.chat_panel.border_title = f" {truncate(chat.title, 44)} "
        await self.chat_view.show_chat(chat)
        self.composer.set_enabled(True)
        self.composer.focus_input()
        self.status_bar.update_status(
            user=self._user_name(),
            chat=chat.title,
            unread=chat.unread,
        )
        self.app.config.settings.last_chat_id = chat.id
        try:
            self.app.config.save_settings()
        except OSError:
            pass

        self.run_worker(self._mark_read(chat), group="read", exclusive=True)
        await self._load_history(chat)

    async def _load_history(self, chat: Chat) -> None:
        try:
            messages = await self.app.service.get_history(chat.id, limit=50)
        except TelegramError as exc:
            self.app.notify(str(exc), title=self.t("error"), severity="error")
            return
        if self._current_chat is None or self._current_chat.id != chat.id:
            return
        self._oldest_id = messages[0].id if messages else None
        self._has_more = len(messages) >= 50
        await self.chat_view.set_messages(chat, messages, self._has_more)
        self.status_bar.update_status(
            user=self._user_name(),
            chat=chat.title,
            unread=chat.unread,
        )

    async def on_chat_view_load_older(self, event: ChatView.LoadOlder) -> None:
        self.run_worker(self._load_older(), group="history", exclusive=True)

    async def _load_older(self) -> None:
        chat = self._current_chat
        if chat is None or not self._has_more or self._oldest_id is None:
            return
        try:
            older = await self.app.service.get_history(
                chat.id, limit=50, offset_id=self._oldest_id
            )
        except TelegramError as exc:
            self.app.notify(str(exc), title=self.t("error"), severity="error")
            return
        if self._current_chat is None or self._current_chat.id != chat.id:
            return
        if older:
            self._oldest_id = older[0].id
        self._has_more = len(older) >= 50
        await self.chat_view.prepend_messages(older, self._has_more, chat.id)

    async def on_composer_message_submitted(
        self, event: Composer.MessageSubmitted
    ) -> None:
        self.run_worker(self._send(event.text), group="send")

    async def _send(self, text: str) -> None:
        chat = self._current_chat
        if chat is None:
            self.app.notify(self.t("error_no_peer"), title=self.t("error"), severity="warning")
            return
        self.composer.set_sending(True)
        try:
            message = await self.app.service.send_message(chat.id, text)
        except TelegramError as exc:
            self.app.notify(str(exc), title=self.t("error_send"), severity="error")
            self.composer.set_text(text)
            return
        finally:
            self.composer.set_sending(False)

        await self.sidebar.touch_chat(
            chat, message.preview_text(t=self.t), message.date
        )
        if self._current_chat is not None and self._current_chat.id == chat.id:
            await self.chat_view.append_message(message, chat.id)

    async def _apply_incoming(self, incoming: Incoming) -> None:
        chat = incoming.chat
        message = incoming.message
        current = self._current_chat
        if current is not None and current.id == chat.id:
            await self.chat_view.append_message(message, chat.id)
            await self.sidebar.touch_chat(
                current, message.preview_text(t=self.t), message.date
            )
            self.run_worker(self._mark_read(current), group="read", exclusive=True)
            return

        unread_delta = 0 if message.out else 1
        await self.sidebar.touch_chat(
            chat,
            message.preview_text(t=self.t),
            message.date,
            unread_delta=unread_delta,
        )
        preview = message.preview_text(60, t=self.t)
        self.app.notify(
            f"{chat.title}: {preview}",
            title=self.t("new_message"),
        )

    async def _mark_read(self, chat: Chat) -> None:
        await self.app.service.mark_read(chat.id)
        await self.sidebar.set_unread(chat.id, 0)
        if self._current_chat is not None and self._current_chat.id == chat.id:
            self._current_chat = self._current_chat.with_updates(unread=0)
            await self.chat_view.update_chat_meta(self._current_chat)
            self.status_bar.update_status(
                user=self._user_name(),
                chat=self._current_chat.title,
                unread=0,
            )

    def _user_name(self) -> str:
        me = self.app.service.me
        return me.display_name if me else ""

    def _refresh_status(self) -> None:
        self.menu_bar.set_user(self._user_name())
        self.status_bar.update_status(
            user=self._user_name(),
            chat=self._current_chat.title if self._current_chat else "",
            unread=self._current_chat.unread if self._current_chat else 0,
        )

    def action_reload_dialogs(self) -> None:
        self.run_worker(self._load_dialogs(), group="dialogs", exclusive=True)

    def action_focus_search(self) -> None:
        self.sidebar.focus_search()

    def action_focus_chats(self) -> None:
        self.sidebar.list_view.focus()

    def action_focus_input(self) -> None:
        self.composer.focus_input()
