from __future__ import annotations

from textual import events
from textual.app import ComposeResult
from textual.containers import Horizontal, Vertical
from textual.message import Message
from textual.widgets import Static, TextArea

from ..i18n import I18N


class MessageInput(TextArea):
    """Multi-line input: Enter sends, Shift+Enter inserts a newline."""

    class Submitted(Message):
        def __init__(self, text: str) -> None:
            super().__init__()
            self.text = text

    async def _on_key(self, event: events.Key) -> None:
        if event.key == "enter":
            event.prevent_default()
            event.stop()
            text = self.text.strip()
            if text:
                self.post_message(self.Submitted(text))
            return
        if event.key == "shift+enter":
            event.prevent_default()
            event.stop()
            self.insert("\n")
            return
        await super()._on_key(event)


class Composer(Vertical):
    """Message composer below the chat view."""

    class MessageSubmitted(Message):
        def __init__(self, text: str) -> None:
            super().__init__()
            self.text = text

    def __init__(self, t: I18N, id: str | None = None) -> None:
        super().__init__(id=id)
        self.t = t
        self._enabled = False

    def compose(self) -> ComposeResult:
        yield Static("", id="composer-hint")
        with Horizontal(id="composer-line"):
            yield Static(">", id="composer-prompt")
            yield MessageInput(
                id="composer-input",
                placeholder=self.t("send_placeholder_disabled"),
            )

    @property
    def input(self) -> MessageInput:
        return self.query_one("#composer-input", MessageInput)

    @property
    def text(self) -> str:
        return self.input.text

    @property
    def hint(self) -> Static:
        return self.query_one("#composer-hint", Static)

    def on_mount(self) -> None:
        self.input.disabled = True

    def set_enabled(self, enabled: bool, placeholder: str | None = None) -> None:
        self._enabled = enabled
        self.input.disabled = not enabled
        self.input.placeholder = (
            placeholder
            if placeholder is not None
            else (self.t("send_placeholder") if enabled else self.t("send_placeholder_disabled"))
        )
        self.hint.update(self.t("composer_hint") if enabled else "")

    def set_text(self, text: str, *, focus: bool = True) -> None:
        self.input.text = text
        self.input.cursor_location = self.input.document.end
        if focus:
            self.input.focus()

    def focus_input(self) -> None:
        if self._enabled:
            self.input.focus()

    def set_sending(self, sending: bool) -> None:
        if sending:
            self.hint.update(self.t("sending"))
        else:
            self.hint.update(self.t("composer_hint") if self._enabled else "")

    def on_message_input_submitted(self, event: MessageInput.Submitted) -> None:
        if not self._enabled:
            return
        self.input.text = ""
        self.post_message(self.MessageSubmitted(event.text))
