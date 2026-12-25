from __future__ import annotations

from rich.markup import escape
from rich.text import Text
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

    def _refresh(self) -> None:
        success = theme_color(self, "tui-sender-out")
        error = theme_color(self, "tui-badge-background")
        accent = theme_color(self, "tui-title")
        muted = theme_color(self, "tui-muted")

        dot = f"[{success}]●[/]" if self._connected else f"[{error}]●[/]"
        connection = (
            self.t("connected") if self._connected else self.t("disconnected")
        )
        parts = [f"{dot} {escape(connection)}"]
        if self._user:
            parts.append(escape(self._user))
        if self._chat:
            chat_text = f"[bold]{escape(self._chat)}[/bold]"
            if self._unread:
                chat_text += (
                    f" [{accent}]· {self._unread} {escape(self.t('unread'))}[/]"
                )
            parts.append(chat_text)
        hint = self._hint if self._hint is not None else self.t("status_hint")
        parts.append(f"[{muted}]{escape(hint)}[/]")
        self.update(Text.from_markup("  │  ".join(parts)))
