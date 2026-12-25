from __future__ import annotations

import asyncio

from rich.cells import cell_len
from rich.markup import escape
from rich.text import Text
from textual import events
from textual.app import ComposeResult
from textual.containers import Vertical
from textual.message import Message
from textual.timer import Timer
from textual.widgets import Input, ListItem, ListView, Static

from ..i18n import I18N
from ..telegram.models import (
    Chat,
    SERVICE_ACTION_KEYS,
    format_chat_time,
)
from .text_utils import fit_text
from .theme import theme_color


class Sidebar(Vertical):
    """Chat list with a local filter."""

    class ChatSelected(Message):
        def __init__(self, chat: Chat) -> None:
            super().__init__()
            self.chat = chat

    def __init__(self, t: I18N, id: str | None = None) -> None:
        super().__init__(id=id)
        self.t = t
        self._all_chats: list[Chat] = []
        self._visible_chats: list[Chat] = []
        self._query = ""
        self._active_chat_id: int | None = None
        self._rebuild_lock = asyncio.Lock()
        self._items: dict[int, ListItem] = {}
        self._row_sigs: dict[int, tuple[object, ...]] = {}
        self._empty_label: str | None = None
        self._search_timer: Timer | None = None
        self._layout_width = 0

    def compose(self) -> ComposeResult:
        yield Input(placeholder=self.t("search_placeholder"), id="chat-search")
        yield ListView(id="chat-list")

    def on_mount(self) -> None:
        self._update_panel_meta()
        self.query_one("#chat-search", Input).tooltip = self.t("search_placeholder")

    def _update_panel_meta(self) -> None:
        title = self.t("chats")
        if self._all_chats:
            title = f"{title} ({len(self._all_chats)})"
        self.border_title = f" {title} "
        self.border_subtitle = " "

    @property
    def list_view(self) -> ListView:
        return self.query_one("#chat-list", ListView)

    @property
    def search_input(self) -> Input:
        return self.query_one("#chat-search", Input)

    @property
    def active_chat(self) -> Chat | None:
        for chat in self._all_chats:
            if chat.id == self._active_chat_id:
                return chat
        return None

    async def set_chats(self, chats: list[Chat]) -> None:
        self._all_chats = sorted(chats, key=lambda chat: chat.sort_key)
        await self._rebuild()

    async def _rebuild(self) -> None:
        async with self._rebuild_lock:
            await self._rebuild_unlocked()
        self._update_panel_meta()

    async def _rebuild_unlocked(self) -> None:
        query = self._query.strip().lower()
        if query:
            visible = [
                chat
                for chat in self._all_chats
                if query in chat.title.lower()
                or query in self._preview(chat).lower()
                or (chat.username is not None and query in chat.username.lower())
            ]
        else:
            visible = list(self._all_chats)
        self._visible_chats = visible

        list_view = self.list_view
        cursor_chat_id = self._cursor_chat_id(list_view)
        self._layout_width = self._row_content_width()

        if not visible:
            empty_text = self.t("no_search_results") if query else self.t("no_chats")
            if self._items or self._empty_label != empty_text:
                await list_view.clear()
                self._items.clear()
                self._row_sigs.clear()
                self._empty_label = empty_text
                await list_view.append(
                    ListItem(
                        Static(empty_text, classes="empty"),
                        classes="chat-empty-item",
                    )
                )
                list_view.index = None
            return

        if self._empty_label is not None:
            await list_view.clear()
            self._items.clear()
            self._row_sigs.clear()
            self._empty_label = None

        visible_ids = {chat.id for chat in visible}
        for chat_id in [cid for cid in self._items if cid not in visible_ids]:
            item = self._items.pop(chat_id)
            self._row_sigs.pop(chat_id, None)
            await item.remove()

        # Add new rows and update changed rows in place instead of clearing
        # and recreating the whole list on every message or search change.
        for chat in visible:
            item = self._items.get(chat.id)
            if item is None:
                item = ListItem(
                    Static(self._chat_renderable(chat), classes="chat-row"),
                    classes="chat-item",
                    name=str(chat.id),
                )
                await list_view.append(item)
                self._items[chat.id] = item
                self._row_sigs[chat.id] = self._chat_signature(chat)
                continue
            signature = self._chat_signature(chat)
            if self._row_sigs.get(chat.id) != signature:
                item.query_one(Static).update(self._chat_renderable(chat))
                self._row_sigs[chat.id] = signature

        # Keep existing widgets, only moving rows whose position changed.
        for index, chat in enumerate(visible):
            item = self._items[chat.id]
            children = list_view.children
            if index < len(children) and children[index] is item:
                continue
            if index < len(children):
                list_view.move_child(item, before=children[index])
            elif children:
                list_view.move_child(item, after=children[-1])

        active_index: int | None = None
        visible_index = {chat.id: index for index, chat in enumerate(visible)}
        for index, chat in enumerate(visible):
            item = self._items[chat.id]
            is_active = chat.id == self._active_chat_id
            item.set_class(is_active, "active")
            if is_active:
                active_index = index

        # Keep the keyboard cursor on the chat the user was navigating to.
        # Background updates (incoming messages, unread counts, search) must
        # not snap the cursor back to the open chat.
        target_index: int | None = None
        if cursor_chat_id is not None and cursor_chat_id in visible_index:
            target_index = visible_index[cursor_chat_id]
        elif active_index is not None:
            target_index = active_index
        elif cursor_chat_id is not None and visible:
            target_index = 0
        list_view.index = target_index

    def _preview(self, chat: Chat) -> str:
        if chat.last_text:
            return chat.last_text
        if chat.last_service_action:
            return self.t(
                SERVICE_ACTION_KEYS.get(chat.last_service_action, "service_message")
            )
        return ""

    def _cursor_chat_id(self, list_view: ListView) -> int | None:
        index = list_view.index
        children = list_view.children
        if index is None or not (0 <= index < len(children)):
            return None
        name = children[index].name
        if not name:
            return None
        try:
            return int(name)
        except (TypeError, ValueError):
            return None

    def _row_content_width(self) -> int:
        """Return the usable text width of one chat row in cells."""
        try:
            width = self.list_view.scrollable_content_region.width - 2
        except Exception:
            width = 0
        if width <= 0:
            outer = self.size.width + 2 if self.size.width else 38
            width = outer - 8
        return max(12, width)

    def _chat_signature(self, chat: Chat) -> tuple[object, ...]:
        return (
            chat.title,
            chat.unread,
            chat.pinned,
            chat.muted,
            format_chat_time(chat.last_date, self.t),
            self._row_content_width(),
        )

    def _chat_renderable(self, chat: Chat) -> Text:
        time_text = format_chat_time(chat.last_date, self.t)
        pinned_color = theme_color(self, "tui-title")
        muted_color = theme_color(self, "tui-subtitle")
        badge_background = theme_color(self, "tui-badge-background")
        badge_foreground = theme_color(self, "tui-badge-foreground")
        dim_color = theme_color(self, "tui-muted")
        marks = ""
        if chat.pinned:
            marks += f"[{pinned_color}]*[/]"
        if chat.muted:
            marks += f"[{muted_color}]-[/]"
        if marks:
            marks += " "
        badge = (
            f" [bold {badge_foreground} on {badge_background}] {chat.unread} [/]"
            if chat.unread
            else ""
        )
        marks_width = cell_len("*" * int(chat.pinned) + "-" * int(chat.muted))
        if marks_width:
            marks_width += 1  # trailing space
        badge_width = cell_len(str(chat.unread)) + 3 if chat.unread else 0
        fixed_width = marks_width + badge_width + 2 + cell_len(time_text)
        title_width = max(1, self._row_content_width() - fixed_width)
        title = escape(fit_text(chat.title, title_width))
        return Text.from_markup(
            f"{marks}[bold]{title}[/bold]{badge}  [{dim_color}]{escape(time_text)}[/]"
        )

    def on_resize(self, event: events.Resize) -> None:
        if not self.is_mounted:
            return
        width = self._row_content_width()
        if width == self._layout_width:
            return
        self._layout_width = width
        if self._row_sigs:
            self._row_sigs.clear()
            self.run_worker(self._rebuild(), group="resize", exclusive=True)

    def refresh_theme(self) -> None:
        """Re-render chat rows after the app theme changed."""
        if not self.is_mounted:
            return
        self._row_sigs.clear()
        self.run_worker(self._rebuild(), group="theme", exclusive=True)

    async def _select_visible(self, index: int) -> None:
        if 0 <= index < len(self._visible_chats):
            await self.select_chat(self._visible_chats[index])

    async def select_chat(self, chat: Chat) -> None:
        self._active_chat_id = chat.id
        self._apply_active()
        self.post_message(self.ChatSelected(chat))

    def _apply_active(self) -> None:
        """Move the highlight bar onto the active chat row."""
        index = next(
            (
                idx
                for idx, chat in enumerate(self._visible_chats)
                if chat.id == self._active_chat_id
            ),
            None,
        )
        for idx, item in enumerate(self.list_view.children):
            item.set_class(idx == index, "active")
        if index is not None:
            self.list_view.index = index

    async def select_first(self) -> None:
        if self._visible_chats:
            await self.select_chat(self._visible_chats[0])

    async def select_chat_by_id(self, chat_id: int | None) -> bool:
        if chat_id is None:
            return False
        for chat in self._visible_chats:
            if chat.id == chat_id:
                await self.select_chat(chat)
                return True
        return False

    async def set_active(self, chat_id: int) -> None:
        if self._active_chat_id == chat_id:
            return
        self._active_chat_id = chat_id
        await self._rebuild()

    async def set_unread(self, chat_id: int, unread: int) -> None:
        updated = False
        chats: list[Chat] = []
        for chat in self._all_chats:
            if chat.id == chat_id and chat.unread != unread:
                chats.append(chat.with_updates(unread=unread))
                updated = True
            else:
                chats.append(chat)
        if updated:
            self._all_chats = sorted(chats, key=lambda item: item.sort_key)
            await self._rebuild()

    async def touch_chat(
        self, chat: Chat, text: str, date, unread_delta: int = 0
    ) -> None:
        """Update preview/time/unread after a new message."""
        chats: list[Chat] = []
        found = False
        for existing in self._all_chats:
            if existing.id == chat.id:
                found = True
                chats.append(
                    existing.with_updates(
                        last_text=text,
                        last_date=date,
                        last_service_action=None,
                        unread=max(0, existing.unread + unread_delta),
                    )
                )
            else:
                chats.append(existing)
        if not found:
            chats.append(
                chat.with_updates(
                    last_text=text,
                    last_date=date,
                    last_service_action=None,
                    unread=unread_delta,
                )
            )
        self._all_chats = sorted(chats, key=lambda item: item.sort_key)
        await self._rebuild()

    async def on_input_changed(self, event: Input.Changed) -> None:
        if event.input.id != "chat-search":
            return
        self._query = event.value
        # Debounce filtering so fast typing does not rebuild the list on every key.
        if self._search_timer is not None:
            self._search_timer.stop()
        self._search_timer = self.set_timer(0.12, self._apply_search)

    def _apply_search(self) -> None:
        self._search_timer = None
        if self.is_mounted:
            self.run_worker(self._rebuild(), group="search", exclusive=True)

    async def on_input_submitted(self, event: Input.Submitted) -> None:
        if event.input.id != "chat-search":
            return
        if self._search_timer is not None:
            self._search_timer.stop()
            self._search_timer = None
        await self._rebuild()
        self.list_view.focus()

    async def on_key(self, event: events.Key) -> None:
        if not self.list_view.has_focus:
            return
        if event.key == "j":
            event.stop()
            event.prevent_default()
            self.list_view.action_cursor_down()
        elif event.key == "k":
            event.stop()
            event.prevent_default()
            self.list_view.action_cursor_up()

    async def on_list_view_selected(self, event: ListView.Selected) -> None:
        name = event.item.name
        if not name:
            return
        try:
            chat_id = int(name)
        except ValueError:
            return
        for chat in self._visible_chats:
            if chat.id == chat_id:
                await self.select_chat(chat)
                return

    def focus_search(self) -> None:
        self.search_input.focus()
