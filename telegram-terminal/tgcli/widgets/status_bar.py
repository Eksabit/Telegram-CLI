from __future__ import annotations

from rich.cells import cell_len
from rich.text import Text
from textual import events
from textual.widgets import Static

from ..i18n import I18N
from .theme import theme_color


class StatusBar(Static):
    """Bottom status line."""

    def __init__(self, t: I18N, id: str | None = None) -> None:
        super().__init__(id=id)
        self.t = t
        self._connected = True
        self._user = ""
        self._chat = ""
        self._unread = 0
        self._hint: str | None = None

    def on_mount(self) -> None:
        self._refresh()

    def on_resize(self, event: events.Resize) -> None:
        self._refresh()

    def update_status(
        self,
        *,
        connected: bool | None = None,
        user: str = "",
        chat: str = "",
        unread: int = 0,
        hint: str | None = None,
    ) -> None:
        if connected is not None:
            self._connected = connected
        self._user = user
        self._chat = chat
        self._unread = unread
        self._hint = hint
        self._refresh()

    def set_connected(self, connected: bool) -> None:
        if self._connected != connected:
            self._connected = connected
            self._refresh()

    def refresh_theme(self) -> None:
        self._refresh()

    def _available_width(self) -> int:
        width = self.size.width if self.is_mounted else 0
        if width <= 0:
            try:
                width = max(1, self.app.size.width - 2)
            except Exception:
                width = 80
        return width

    def _refresh(self) -> None:
        success = theme_color(self, "tui-sender-out")
        error = theme_color(self, "tui-badge-background")
        accent = theme_color(self, "tui-title")
        muted = theme_color(self, "tui-muted")

        connection = (
            self.t("connected") if self._connected else self.t("disconnected")
        )
        connection_text = Text()
        connection_text.append("●", style=success if self._connected else error)
        connection_text.append(" " + connection)

        user_text = Text(self._user) if self._user else None
        chat_text: Text | None = None
        if self._chat:
            chat_text = Text(self._chat, style="bold")
            if self._unread:
                chat_text.append(
                    f" · {self._unread} {self.t('unread')}", style=accent
                )
        hint = self._hint if self._hint is not None else self.t("status_hint")
        hint_text = Text(hint, style=muted) if hint else None

        parts: dict[str, Text | None] = {
            "connection": connection_text,
            "user": user_text,
            "chat": chat_text,
            "hint": hint_text,
        }
        available = self._available_width()
        separator = Text("  │  ", style=muted)
        separator_width = cell_len(separator.plain)

        # Select parts by importance. The user name is decorative and may be
        # dropped first; chat and hint are truncated with an ellipsis.
        selected: dict[str, Text] = {}
        used = 0
        for key in ("connection", "hint", "chat", "user"):
            part = parts[key]
            if part is None or not part.plain:
                continue
            sep_width = separator_width if selected else 0
            part_width = cell_len(part.plain)
            if used + sep_width + part_width <= available:
                selected[key] = part
                used += sep_width + part_width
                continue
            if key == "user":
                continue
            remaining = available - used - sep_width
            if key == "connection" or remaining >= 8:
                if remaining <= 0:
                    if key == "connection":
                        continue
                    continue
                clipped = part.copy()
                clipped.truncate(remaining, overflow="ellipsis")
                if clipped.plain:
                    selected[key] = clipped
                    used += sep_width + cell_len(clipped.plain)

        rendered = Text()
        for key in ("connection", "user", "chat", "hint"):
            part = selected.get(key)
            if part is None:
                continue
            if rendered.plain:
                rendered.append_text(separator)
            rendered.append_text(part)
        self.update(rendered)
