from __future__ import annotations

from rich.markup import escape
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import VerticalScroll
from textual.screen import ModalScreen
from textual.widgets import Button, Static


class HelpScreen(ModalScreen[None]):
    """Keyboard help modal."""

    BINDINGS = [
        Binding("escape", "dismiss", "Закрыть", show=False),
        Binding("q", "dismiss", "Закрыть", show=False),
        Binding("f1", "dismiss", "Закрыть", show=False),
    ]

    def compose(self) -> ComposeResult:
        t = self.app.i18n
        with VerticalScroll(id="help-box"):
            yield Static(escape(t("help_text")), id="help-text")
            yield Button(t("close"), id="help-close", variant="primary")

    def on_mount(self) -> None:
        self.query_one("#help-box").border_title = f" {self.app.i18n('help_title')} "

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "help-close":
            self.dismiss()
