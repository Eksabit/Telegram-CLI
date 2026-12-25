from __future__ import annotations

import asyncio

from rich.markup import escape
from rich.text import Text
from textual import events
from textual.app import ComposeResult
from textual.containers import Vertical, VerticalScroll
from textual.message import Message
from textual.widgets import Button, Static

from ..i18n import I18N
from ..telegram.models import (
    CHAT_KIND_KEYS,
    Chat,
    Message as ChatMessage,
    format_date_label,
    local_time,
)
from .message import MessageWidget
from .text_utils import fit_text
from .theme import theme_color


class ChatView(Vertical):
    """Message history for the selected chat."""

    #: Maximum messages kept mounted in one chat view.
    MAX_HISTORY = 500

    class LoadOlder(Message):
        """Posted when the user asks for older messages."""

    def __init__(self, t: I18N, id: str | None = None) -> None:
        super().__init__(id=id)
        self.t = t
        self._chat: Chat | None = None
        self._history: list[ChatMessage] = []
        self._has_more = False
        self._lock = asyncio.Lock()

    def compose(self) -> ComposeResult:
        with Vertical(id="chat-header"):
            yield Static("", id="chat-subtitle")
        load_button = Button(self.t("load_older"), id="load-older")
        load_button.display = False
        yield load_button
        with VerticalScroll(id="messages"):
            yield Static(self.t("no_chat_selected"), id="chat-empty", classes="empty")

    @property
    def scroll(self) -> VerticalScroll:
        return self.query_one("#messages", VerticalScroll)

    @property
    def load_button(self) -> Button:
        return self.query_one("#load-older", Button)

    @property
    def history(self) -> list[ChatMessage]:
        return list(self._history)

    async def show_chat(self, chat: Chat) -> None:
        async with self._lock:
            self._chat = chat
            self._history = []
            self._has_more = False
            self._update_header(chat)
            await self._render_messages(empty_text=self.t("loading_history"))

    async def update_chat_meta(self, chat: Chat) -> None:
        if self._chat is None or self._chat.id != chat.id:
            return
        self._chat = chat
        self._update_header(chat)

    async def set_messages(
        self, chat: Chat, messages: list[ChatMessage], has_more: bool
    ) -> None:
        async with self._lock:
            if self._chat is None or self._chat.id != chat.id:
                return
            # A live message may have arrived while the history was loading;
            # keep it instead of dropping it when the fetched page is applied.
            fetched = {message.id for message in messages}
            merged = {
                message.id: message
                for message in self._history
                if message.id not in fetched
            }
            merged.update({message.id: message for message in messages})
            ordered = [merged[message_id] for message_id in sorted(merged)]
            trimmed = len(ordered) > self.MAX_HISTORY
            if trimmed:
                ordered = ordered[-self.MAX_HISTORY :]
            self._chat = chat
            self._history = ordered
            self._has_more = has_more and not trimmed
            self._update_header(chat)
            await self._render_messages(empty_text=self.t("no_messages"))
            self.call_after_refresh(self._scroll_to_end)

    async def append_message(
        self, message: ChatMessage, chat_id: int | None = None
    ) -> None:
        async with self._lock:
            if self._chat is None:
                return
            if chat_id is not None and self._chat.id != chat_id:
                return
            # A message sent from this client can arrive twice: once as the
            # return value of send_message and once as a live update.
            if any(existing.id == message.id for existing in self._history):
                return
            at_end = self.scroll.is_vertical_scroll_end
            previous_date = (
                local_time(self._history[-1].date).date() if self._history else None
            )
            self._history.append(message)
            if len(self._history) > self.MAX_HISTORY:
                self._history = self._history[-self.MAX_HISTORY :]
                self._has_more = False
                await self._render_messages(empty_text=self.t("no_messages"))
                if at_end:
                    self.call_after_refresh(self._scroll_to_end)
                return

            # The "no messages" / "loading" placeholder must disappear once a
            # real message arrives.
            for placeholder in [
                child for child in self.scroll.children if child.has_class("empty")
            ]:
                await placeholder.remove()

            widgets: list[Static] = []
            if previous_date != local_time(message.date).date():
                separator = format_date_label(message.date, self.t)
                widgets.append(Static(f"── {separator} ──", classes="date-separator"))
            widgets.append(MessageWidget(message, self.t))
            await self.scroll.mount_all(widgets)
            if at_end:
                self.call_after_refresh(self._scroll_to_end)

    async def prepend_messages(
        self, older: list[ChatMessage], has_more: bool, chat_id: int | None = None
    ) -> None:
        async with self._lock:
            if chat_id is not None and (
                self._chat is None or self._chat.id != chat_id
            ):
                return
            if not older:
                self._has_more = False
                self._update_load_button()
                return
            if len(self._history) >= self.MAX_HISTORY:
                self._has_more = False
                self._update_load_button()
                return

            existing_ids = {message.id for message in self._history}
            fresh: list[ChatMessage] = []
            seen: set[int] = set()
            for message in older:
                if message.id in existing_ids or message.id in seen:
                    continue
                seen.add(message.id)
                fresh.append(message)
            if not fresh:
                self._has_more = False
                self._update_load_button()
                return
            fresh.sort(key=lambda item: item.id)

            available = self.MAX_HISTORY - len(self._history)
            trimmed = len(fresh) > available
            if trimmed:
                fresh = fresh[-available:]

            if not self._history:
                self._history = fresh
                self._has_more = has_more and not trimmed
                await self._render_messages(empty_text=self.t("no_messages"))
                return

            old_height = self.scroll.virtual_size.height
            old_scroll = self.scroll.scroll_y
            first_child = self.scroll.children[0] if self.scroll.children else None

            # If the older page ends on the same day as the current top
            # message, the existing leading date separator is now duplicated.
            last_new_date = local_time(fresh[-1].date).date()
            first_old_date = local_time(self._history[0].date).date()
            if (
                last_new_date == first_old_date
                and first_child is not None
                and first_child.has_class("date-separator")
            ):
                await first_child.remove()
                first_child = (
                    self.scroll.children[0] if self.scroll.children else None
                )

            widgets: list[Static] = []
            previous_date = None
            for message in fresh:
                message_date = local_time(message.date).date()
                if previous_date != message_date:
                    separator = format_date_label(message.date, self.t)
                    widgets.append(
                        Static(f"── {separator} ──", classes="date-separator")
                    )
                    previous_date = message_date
                widgets.append(MessageWidget(message, self.t))

            self._history = sorted(
                [*fresh, *self._history], key=lambda item: item.id
            )
            self._has_more = has_more and not trimmed
            if first_child is not None:
                await self.scroll.mount_all(widgets, before=first_child)
            else:
                await self.scroll.mount_all(widgets)
            self._update_load_button()
            self.call_after_refresh(self._restore_scroll, old_scroll, old_height)

    def _restore_scroll(self, old_scroll: float, old_height: int) -> None:
        delta = self.scroll.virtual_size.height - old_height
        self.scroll.scroll_to(y=old_scroll + max(delta, 0), animate=False)

    def _update_header(self, chat: Chat) -> None:
        parts = [self.t(CHAT_KIND_KEYS[chat.kind])]
        if chat.kind.value in ("user", "bot"):
            parts.append(self.t("online") if chat.online else self.t("offline"))
        if chat.username:
            parts.append(f"@{chat.username}")
        if chat.unread:
            parts.append(f"{chat.unread} {self.t('unread')}")
        subtitle = self.query_one("#chat-subtitle", Static)
        width = subtitle.size.width
        if width <= 0:
            width = max(10, self.size.width - 2) if self.size.width else 80
        label = fit_text(" · ".join(parts), width)
        color = theme_color(self, "tui-title")
        subtitle.update(
            Text.from_markup(f"[{color}]" + escape(label) + f"[/{color}]")
        )

    def _scroll_to_end(self) -> None:
        self.scroll.scroll_end(animate=False)

    def on_resize(self, event: events.Resize) -> None:
        if self._chat is not None and self.is_mounted:
            self._update_header(self._chat)

    def refresh_theme(self) -> None:
        """Re-render Rich text after the app theme changed."""
        if self._chat is not None:
            self._update_header(self._chat)

    async def _render_messages(self, empty_text: str) -> None:
        scroll = self.scroll
        await scroll.remove_children()
        self._update_load_button()

        if not self._history:
            await scroll.mount(Static(empty_text, classes="empty"))
            return

        widgets: list[Static] = []
        previous_date = None
        for message in self._history:
            message_date = local_time(message.date).date()
            if previous_date != message_date:
                separator = format_date_label(message.date, self.t)
                widgets.append(Static(f"── {separator} ──", classes="date-separator"))
                previous_date = message_date
            widgets.append(MessageWidget(message, self.t))
        await scroll.mount_all(widgets)

    def _update_load_button(self) -> None:
        button = self.load_button
        button.display = self._has_more
        button.label = self.t("load_older")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "load-older":
            self.post_message(self.LoadOlder())
