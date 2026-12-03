from __future__ import annotations

from rich.text import Text
from textual.widgets import Static

from ..i18n import I18N
from ..telegram.models import MEDIA_LABEL_KEYS, MediaKind, Message, format_time
from .theme import theme_color


def media_label(kind: MediaKind | None, t: I18N) -> str:
    if kind is None:
        return ""
    return t(MEDIA_LABEL_KEYS[kind])


class MessageWidget(Static):
    """A single message bubble."""

    def __init__(self, message: Message, t: I18N) -> None:
        self.message = message
        self.t = t
        if message.service:
            classes = "message service"
        elif message.out:
            classes = "message out"
        else:
            classes = "message in"
        super().__init__(self._build_text(), classes=classes)

    def on_mount(self) -> None:
        self.refresh_theme()

    def refresh_theme(self) -> None:
        self.update(self._build_text())

    def _build_text(self) -> Text:
        message = self.message
        t = self.t
        text = Text()

        if message.service:
            service_color = theme_color(self, "tui-frame")
            time_color = theme_color(self, "tui-title")
            label = message.service_label(t)
            if message.sender_name:
                text.append(message.sender_name, style="bold")
                text.append(" ")
            text.append(label, style=f"italic {service_color}")
            text.append("  ")
            text.append(format_time(message.date), style=time_color)
            text.justify = "center"
            return text

        time_color = theme_color(self, "tui-title")
        sender_in = theme_color(self, "tui-sender-in")
        sender_out = theme_color(self, "tui-sender-out")
        muted = theme_color(self, "tui-muted")

        stamp = format_time(message.date)
        name = t("you") if message.out else (message.sender_name or "?")
        prefix = f"{stamp} <{name}> "
        text.append(stamp, style=time_color)
        text.append(
            f" <{name}> ",
            style=f"bold {sender_out if message.out else sender_in}",
        )
        if message.edited:
            text.append(f"{t('edited')} ", style=f"italic {muted}")

        body = message.text
        if not body and message.media:
            body = media_label(message.media, t)
        if not body:
            body = "—"
        lines = body.split("\n")
        text.append(lines[0])
        for line in lines[1:]:
            text.append("\n" + " " * len(prefix) + line)

        if message.media and message.text:
            text.append(
                "\n" + " " * len(prefix) + media_label(message.media, t),
                style=muted,
            )

        return text
