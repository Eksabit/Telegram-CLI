from __future__ import annotations

import asyncio
import logging
from pathlib import Path
from typing import Any

from textual.app import App
from textual.binding import Binding
from textual.theme import Theme

from .config import DEFAULT_THEME, Config, load_config, setup_logging
from .i18n import I18N
from .messages import IncomingMessage
from .screens.help import HelpScreen
from .screens.login import LoginScreen
from .screens.main import MainScreen
from .telegram.service import TelegramService, disable_eager_task_factory
from .themes import THEMES, tui_defaults

logger = logging.getLogger("tgcli.app")


class TgCliApp(App):
    """Textual application entry point."""

    CSS_PATH = str(Path(__file__).parent / "styles" / "app.tcss")
    TITLE = "TG CLI"
    SUB_TITLE = ""
    COMMAND_PALETTE_BINDING = "ctrl+p"
    BINDINGS = [
        Binding("ctrl+q", "quit", "Выход", show=False),
        Binding("f1", "help", "Помощь", show=False),
        Binding("f10", "quit", "Выход", show=False),
    ]

    def __init__(
        self,
        config: Config | None = None,
        service: Any | None = None,
        language: str | None = None,
        session_path: str | Path | None = None,
    ) -> None:
        super().__init__()
        self.config = config or load_config(session_path=session_path)
        setup_logging(self.config.log_dir)
        self._disconnect_started = False
        logger.info("using session file %s", self.config.session_path)
        self.i18n = I18N(language or self.config.settings.language)
        self.service = service or TelegramService(self.config)

        for theme in THEMES:
            self.register_theme(theme)
        saved_theme = self.config.settings.theme
        self.theme = (
            saved_theme if saved_theme in self.available_themes else DEFAULT_THEME
        )

    def get_theme_variable_defaults(self) -> dict[str, str]:
        """Fallbacks for TUI variables when a built-in theme is selected."""
        return tui_defaults(self.current_theme)

    def on_mount(self) -> None:
        # Persist palette theme changes and refresh Rich-rendered widgets.
        self.theme_changed_signal.subscribe(self, self._on_theme_changed)
        # Must happen before LoginScreen starts its Telethon worker: Textual
        # enables an eager task factory that Telethon cannot cope with.
        disable_eager_task_factory()
        self.push_screen(LoginScreen())

    def _on_theme_changed(self, theme: Theme) -> None:
        if self.config.settings.theme != theme.name:
            self.config.settings.theme = theme.name
            try:
                self.config.save_settings()
            except OSError:
                logger.debug("could not save theme setting", exc_info=True)

        for screen in self.screen_stack:
            for widget in screen.walk_children():
                refresh = getattr(widget, "refresh_theme", None)
                if refresh is not None and widget.is_mounted:
                    refresh()

    def on_incoming_message(self, event: IncomingMessage) -> None:
        # A modal screen (e.g. help) may be on top, but live updates should
        # still reach the main screen underneath it.
        for screen in reversed(self.screen_stack):
            if isinstance(screen, MainScreen):
                screen.handle_incoming(event.incoming)
                break

    def action_help(self) -> None:
        self.push_screen(HelpScreen())

    async def action_quit(self) -> None:
        """Disconnect cleanly before leaving the alternate screen."""
        if not self._disconnect_started:
            self._disconnect_started = True
            try:
                await asyncio.wait_for(self.service.disconnect(), timeout=5)
            except Exception:
                logger.debug("disconnect on quit failed", exc_info=True)
        self.exit()

    def on_unmount(self) -> None:
        if self._disconnect_started:
            return
        self._disconnect_started = True
        try:
            # Fallback for exits that bypass action_quit (signals, test
            # contexts). Pass the bound method, not a coroutine, so no
            # coroutine is left un-awaited if the worker never starts.
            self.run_worker(
                self.service.disconnect,
                group="shutdown",
                exit_on_error=False,
            )
        except Exception:
            logger.debug("disconnect on unmount failed", exc_info=True)
