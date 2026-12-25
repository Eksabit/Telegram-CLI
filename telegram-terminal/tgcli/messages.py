"""Textual messages posted by the Telegram service and widgets."""

from __future__ import annotations

from textual.message import Message as TextualMessage

from .telegram.models import Incoming


class IncomingMessage(TextualMessage):
    """A live Telegram update, posted to the app from the service callback."""

    def __init__(self, incoming: Incoming) -> None:
        super().__init__()
        self.incoming = incoming


class ConnectionChanged(TextualMessage):
    """Posted to the app when Telegram connection state changes."""

    def __init__(self, connected: bool) -> None:
        super().__init__()
        self.connected = connected
