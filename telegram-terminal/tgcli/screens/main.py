from __future__ import annotations

import asyncio
import logging

from textual import events
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.screen import Screen

from ..messages import ConnectionChanged, IncomingMessage
from ..telegram.models import Chat, Incoming
from ..telegram.service import TelegramError
from ..widgets import (
    ChatView,
    Composer,
    KeyBar,
    Sidebar,
    StatusBar,
)
from ..widgets.text_utils import fit_text

logger = logging.getLogger("tgcli.main")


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
        self._drafts: dict[int, str] = {}
        self._incoming_queue: asyncio.Queue[Incoming] = asyncio.Queue()
        self._send_queue: asyncio.Queue[tuple[Chat, str]] = asyncio.Queue()
        self._pending_sends = 0
        self._was_connected: bool | None = None
        self._sidebar_width = 0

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
    def chat_panel(self) -> Vertical:
        return self.query_one("#chat-panel", Vertical)

    def compose(self) -> ComposeResult:
        t = self.app.i18n
        with Vertical(id="main"):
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
        service = self.app.service
        service.set_message_handler(self._service_message)
        setter = getattr(service, "set_connection_handler", None)
        if callable(setter):
            setter(self._service_connection_changed)
        connected = True
        checker = getattr(service, "is_connected", None)
        if callable(checker):
            try:
                connected = bool(checker())
            except Exception:
                connected = True
        self._was_connected = connected
        self.status_bar.update_status(user=self._user_name(), connected=connected)
        self._apply_responsive_layout()
        self._refresh_status()
        self.run_worker(self._consume_incoming(), group="incoming", exclusive=True)
        self.run_worker(self._consume_send_queue(), group="send", exclusive=True)
        self.run_worker(self._load_dialogs(), group="dialogs", exclusive=True)

    @staticmethod
    def _sidebar_width_for(screen_width: int) -> int:
        if screen_width >= 100:
            return 38
        if screen_width >= 80:
            return 34
        if screen_width >= 64:
            return 28
        return max(20, screen_width // 3)

    def on_resize(self, event: events.Resize) -> None:
        self._apply_responsive_layout()

    def _apply_responsive_layout(self) -> None:
        width = self._sidebar_width_for(self.app.size.width)
        if width != self._sidebar_width and self.sidebar.is_mounted:
            self._sidebar_width = width
            self.sidebar.styles.width = width
        self._update_chat_title()

    def _update_chat_title(self) -> None:
        if self._current_chat is None:
            return
        panel_width = max(10, self.app.size.width - self._sidebar_width)
        budget = max(8, panel_width - 6)
        self.chat_panel.border_title = (
            f" {fit_text(self._current_chat.title, budget)} "
        )

    async def _service_message(self, incoming: Incoming) -> None:
        self.app.post_message(IncomingMessage(incoming))

    def handle_incoming(self, incoming: Incoming) -> None:
        self._incoming_queue.put_nowait(incoming)

    def _service_connection_changed(self, connected: bool) -> None:
        if self.is_mounted:
            self.post_message(ConnectionChanged(connected))

    def on_connection_changed(self, event: ConnectionChanged) -> None:
        previous = self._was_connected
        self._was_connected = event.connected
        self.status_bar.set_connected(event.connected)
        if not event.connected and previous is not False:
            self.app.notify(
                self.t("connection_lost"),
                title=self.t("error"),
                severity="warning",
            )

    async def _consume_incoming(self) -> None:
        """Apply live Telegram updates sequentially to preserve their order."""
        while True:
            incoming = await self._incoming_queue.get()
            try:
                await self._apply_incoming(incoming)
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("failed to apply incoming message")
            finally:
                self._incoming_queue.task_done()

    async def _consume_send_queue(self) -> None:
        """Send queued messages one by one so they keep their order."""
        while True:
            chat, text = await self._send_queue.get()
            try:
                await self._send(chat, text)
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("failed to send queued message")
            finally:
                self._send_queue.task_done()
                self._pending_sends = max(0, self._pending_sends - 1)
                if self._pending_sends == 0 and self.composer.is_mounted:
                    self.composer.set_sending(False)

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
        except Exception:
            logger.exception("unexpected iter_dialogs failure")
            self.app.notify(
                self.t("error"), title=self.t("error"), severity="error"
            )
            self.status_bar.update_status(user=self._user_name())
            return

        await self.sidebar.set_chats(chats)
        if not chats:
            if self._current_chat is None:
                self.status_bar.update_status(
                    user=self._user_name(), hint=self.t("no_chats")
                )
            else:
                self._refresh_status()
            return

        current = self._current_chat
        if current is not None:
            fresh = next((chat for chat in chats if chat.id == current.id), None)
            if fresh is not None:
                # Reloading dialogs must not reopen the current chat and reset
                # its loaded history, scroll position or composer draft.
                self._current_chat = fresh
                self._update_chat_title()
                await self.chat_view.update_chat_meta(fresh)
                await self.sidebar.set_active(fresh.id)
                self.composer.set_enabled(True)
                self.status_bar.update_status(
                    user=self._user_name(),
                    chat=fresh.title,
                    unread=fresh.unread,
                )
                if fresh.unread:
                    self.run_worker(
                        self._mark_read(fresh), group="read", exclusive=True
                    )
                return

        target = self.app.config.settings.last_chat_id
        selected = await self.sidebar.select_chat_by_id(target)
        if not selected:
            await self.sidebar.select_first()
        self._refresh_status()

    async def on_sidebar_chat_selected(self, event: Sidebar.ChatSelected) -> None:
        self.run_worker(self._open_chat(event.chat), group="chat", exclusive=True)

    async def _open_chat(self, chat: Chat) -> None:
        previous = self._current_chat
        if (
            previous is not None
            and previous.id == chat.id
            and self.chat_view.history
        ):
            self.composer.set_enabled(True)
            self.composer.focus_input()
            return
        switching = previous is None or previous.id != chat.id
        if switching and previous is not None:
            draft = self.composer.text
            if draft.strip():
                self._drafts[previous.id] = draft
            else:
                self._drafts.pop(previous.id, None)

        self._current_chat = chat
        self._oldest_id = None
        self._has_more = True

        self.app.sub_title = chat.title
        self._update_chat_title()
        await self.chat_view.show_chat(chat)
        self.composer.set_enabled(True)
        if switching:
            self.composer.set_text(self._drafts.pop(chat.id, ""), focus=False)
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
            logger.debug("could not save last chat", exc_info=True)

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
        chat = self._current_chat
        if chat is None:
            self.app.notify(
                self.t("error_no_peer"),
                title=self.t("error"),
                severity="warning",
            )
            return
        self._drafts.pop(chat.id, None)
        self._pending_sends += 1
        self.composer.set_sending(True)
        self._send_queue.put_nowait((chat, event.text))

    def _restore_failed_text(self, chat_id: int, text: str) -> None:
        current = self._current_chat
        if current is not None and current.id == chat_id:
            current_text = self.composer.text
            if not current_text.strip():
                self.composer.set_text(text)
            else:
                self.composer.set_text(text + "\n" + current_text, focus=False)
            return
        existing = self._drafts.get(chat_id, "")
        self._drafts[chat_id] = text if not existing else text + "\n" + existing

    async def _send(self, chat: Chat, text: str) -> None:
        try:
            message = await self.app.service.send_message(chat.id, text)
        except TelegramError as exc:
            self.app.notify(str(exc), title=self.t("error_send"), severity="error")
            self._restore_failed_text(chat.id, text)
            return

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
