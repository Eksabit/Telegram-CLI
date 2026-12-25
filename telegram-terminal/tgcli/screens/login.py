from __future__ import annotations

import asyncio
import logging

from rich.markup import escape
from textual import events
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import VerticalScroll
from textual.screen import Screen
from textual.widgets import Button, Input, Static

from ..telegram.service import PasswordNeeded, TelegramError
from ..widgets.key_bar import KeyBar
from .main import MainScreen

logger = logging.getLogger("tgcli.login")

LOGO = r"""
  ████████╗ ██████╗      ██████╗██╗     ██╗
  ╚══██╔══╝██╔════╝     ██╔════╝██║     ██║
     ██║   ██║  ███╗    ██║     ██║     ██║
     ██║   ██║   ██║    ██║     ██║     ██║
     ██║   ╚██████╔╝    ╚██████╗███████╗██║
     ╚═╝    ╚═════╝      ╚═════╝╚══════╝╚═╝
"""


class LoginScreen(Screen):
    """Phone / code / 2FA login flow."""

    BINDINGS = [
        Binding("f5", "retry_connect", "Повторить", show=False),
    ]

    #: Seconds to wait for the initial connection / authorization check.
    CONNECT_TIMEOUT = 30.0
    #: Seconds to wait for auth requests (send code, sign in).
    REQUEST_TIMEOUT = 30.0

    def __init__(self) -> None:
        super().__init__()
        self._state = "connecting"
        self._busy = False
        self._finished = False

    def compose(self) -> ComposeResult:
        t = self.app.i18n
        with VerticalScroll(id="login-box"):
            yield Static(LOGO, id="login-logo")
            yield Static(
                f"[bold]{escape(t('login_title'))}[/bold]\n[dim]{escape(t('login_caption'))}[/dim]",
                id="login-title",
            )
            yield Static("", id="login-status")
            yield Input(
                placeholder=t("login_phone_placeholder"),
                id="login-input",
            )
            yield Button(t("login_continue"), id="login-submit", variant="primary")
        yield KeyBar(
            [
                ("Enter", t("login_continue")),
                ("F5", t("login_retry")),
                ("F1", t("help_title")),
                ("F10", t("quit")),
            ],
            id="login-keybar",
        )

    def on_mount(self) -> None:
        self.query_one("#login-box").border_title = f" {self.app.i18n('login_border')} "
        self._apply_responsive_layout()
        # Keep the phone field editable while the connection is being
        # established: a slow/blocked network must never leave the user
        # staring at a disabled input with no way to type.
        self._set_connecting(True)
        self._set_status(self.app.i18n("connecting"))
        self.input.focus()
        self.run_worker(self._connect(), group="login-connect", exclusive=True)

    def on_resize(self, event: events.Resize) -> None:
        self._apply_responsive_layout()

    def _apply_responsive_layout(self) -> None:
        """Hide the ASCII logo when there is not enough room for it."""
        if not self.is_mounted:
            return
        logo = self.query_one("#login-logo", Static)
        width, height = self.app.size
        logo.display = width >= 58 and height >= 28

    @property
    def input(self) -> Input:
        return self.query_one("#login-input", Input)

    @property
    def status(self) -> Static:
        return self.query_one("#login-status", Static)

    @property
    def submit_button(self) -> Button:
        return self.query_one("#login-submit", Button)

    async def _connect(self) -> None:
        try:
            authorized = await asyncio.wait_for(
                self.app.service.connect(), timeout=self.CONNECT_TIMEOUT
            )
        except TimeoutError:
            logger.warning("connect timed out after %.0fs", self.CONNECT_TIMEOUT)
            await self._reset_connection()
            self._enter_phone(self.app.i18n("login_connect_failed"), error=True)
            return
        except TelegramError as exc:
            await self._reset_connection()
            self._enter_phone(str(exc), error=True)
            return
        except Exception:
            logger.exception("connect failed unexpectedly")
            await self._reset_connection()
            self._enter_phone(self.app.i18n("login_connect_failed"), error=True)
            return

        if authorized:
            try:
                await asyncio.wait_for(
                    self._finish(), timeout=self.CONNECT_TIMEOUT
                )
            except TimeoutError:
                logger.warning("finish timed out after %.0fs", self.CONNECT_TIMEOUT)
                await self._reset_connection()
                self._enter_phone(self.app.i18n("login_connect_failed"), error=True)
            except TelegramError as exc:
                self._enter_phone(str(exc), error=True)
            except Exception:
                logger.exception("finish failed unexpectedly")
                self._enter_phone(self.app.i18n("login_connect_failed"), error=True)
            return

        self._enter_phone()

    async def _reset_connection(self) -> None:
        """Best-effort cleanup after a failed connection attempt."""
        reset = getattr(self.app.service, "reset_connection", None)
        try:
            if reset is not None:
                await asyncio.wait_for(reset(), timeout=5)
            else:
                await asyncio.wait_for(self.app.service.disconnect(), timeout=5)
        except Exception:
            logger.debug("disconnect after failure failed", exc_info=True)

    def action_retry_connect(self) -> None:
        """Re-run the initial connection check (F5 on the login screen)."""
        if self._busy or self._finished:
            return
        if self._state == "phone":
            self._set_connecting(True)
            self._set_status(self.app.i18n("connecting"))
            self.run_worker(self._connect(), group="login-connect", exclusive=True)
        elif self._state in ("code", "password"):
            self.run_worker(
                self._retry_current_connection(),
                group="login-connect",
                exclusive=True,
            )

    async def _retry_current_connection(self) -> None:
        """Reconnect while keeping the code/password step and entered text."""
        if self._busy or self._finished:
            return
        self._set_busy(True)
        self._set_status(self.app.i18n("connecting"))
        try:
            await self._reset_connection()
            authorized = await asyncio.wait_for(
                self.app.service.connect(), timeout=self.CONNECT_TIMEOUT
            )
            if authorized:
                await self._finish()
            else:
                prompt = {
                    "code": "login_code",
                    "password": "login_password",
                }.get(self._state, "login_phone")
                self._set_status(self.app.i18n(prompt))
        except TimeoutError:
            logger.warning("reconnect timed out after %.0fs", self.CONNECT_TIMEOUT)
            await self._reset_connection()
            self._set_status(self.app.i18n("login_request_timeout"), error=True)
        except TelegramError as exc:
            self._set_status(str(exc), error=True)
        except Exception:
            logger.exception("reconnect failed unexpectedly")
            self._set_status(self.app.i18n("login_connect_failed"), error=True)
        finally:
            if not self._finished and self.is_mounted:
                self._set_busy(False)
                self.input.focus()

    async def _submit(self) -> None:
        if self._busy or self._finished:
            return
        if self._state == "connecting":
            self._set_status(self.app.i18n("login_wait_connect"))
            return
        value = self.input.value.strip()
        if not value:
            self._set_status(self.app.i18n(f"login_invalid_{self._state}"), error=True)
            return

        self._set_busy(True)
        try:
            if self._state == "phone":
                await asyncio.wait_for(
                    self.app.service.request_code(value),
                    timeout=self.REQUEST_TIMEOUT,
                )
                self._state = "code"
                self._set_input("code")
                self._set_status(self.app.i18n("login_code_sent"))
            elif self._state == "code":
                try:
                    await asyncio.wait_for(
                        self.app.service.sign_in_code(value),
                        timeout=self.REQUEST_TIMEOUT,
                    )
                except PasswordNeeded:
                    self._state = "password"
                    self._set_input("password")
                    self._set_status(self.app.i18n("login_password"))
                else:
                    await self._finish()
            elif self._state == "password":
                await asyncio.wait_for(
                    self.app.service.sign_in_password(value),
                    timeout=self.REQUEST_TIMEOUT,
                )
                await self._finish()
        except TimeoutError:
            logger.warning("login request timed out")
            await self._reset_connection()
            self._set_status(self.app.i18n("login_request_timeout"), error=True)
        except TelegramError as exc:
            self._set_status(str(exc), error=True)
        except Exception:
            logger.exception("login action failed")
            self._set_status(self.app.i18n("login_connect_failed"), error=True)
        finally:
            if not self._finished:
                self._set_busy(False)
                self.input.focus()

    async def _finish(self) -> None:
        if self._finished:
            return
        me = await asyncio.wait_for(
            self.app.service.get_me(), timeout=self.REQUEST_TIMEOUT
        )
        self.app.sub_title = (
            f"@{me.username}" if me.username else me.display_name
        )
        self._set_status(self.app.i18n("connected"))
        # Don't await the screen switch from a worker owned by this screen:
        # removing the login screen cancels its workers, which would also cancel
        # the shared AwaitComplete future awaited by the app and kill the app loop.
        self.app.switch_screen(MainScreen())
        self._finished = True

    def _enter_phone(self, message: str | None = None, error: bool = False) -> None:
        """Return to the phone step, keeping anything the user already typed."""
        self._state = "phone"
        self._set_busy(False)
        self._set_connecting(False)
        input_widget = self.input
        input_widget.password = False
        input_widget.placeholder = self.app.i18n("login_phone_placeholder")
        if self.is_mounted:
            input_widget.focus()
        self._set_status(message or self.app.i18n("login_phone"), error=error)

    def _set_connecting(self, connecting: bool) -> None:
        if not self.is_mounted:
            return
        self.submit_button.disabled = connecting
        self.submit_button.label = self.app.i18n(
            "login_sending" if connecting else "login_continue"
        )

    def _set_input(self, state: str) -> None:
        t = self.app.i18n
        input_widget = self.input
        input_widget.password = state == "password"
        input_widget.value = ""
        if state == "phone":
            input_widget.placeholder = t("login_phone_placeholder")
            self._set_status(t("login_phone"))
        elif state == "code":
            input_widget.placeholder = t("login_code_placeholder")
            self._set_status(t("login_code"))
        else:
            input_widget.placeholder = t("login_password_placeholder")
        if self.is_mounted:
            input_widget.focus()

    def _set_busy(self, busy: bool) -> None:
        self._busy = busy
        if not self.is_mounted:
            return
        self.input.disabled = busy
        self.submit_button.disabled = busy
        self.submit_button.label = (
            self.app.i18n("login_sending") if busy else self.app.i18n("login_continue")
        )

    def _set_status(self, text: str, error: bool = False) -> None:
        self.status.update(escape(text))
        self.status.set_class(error, "error")

    def on_input_submitted(self, event: Input.Submitted) -> None:
        if event.input.id == "login-input":
            self.run_worker(self._submit(), group="login-submit", exclusive=True)

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "login-submit":
            self.run_worker(self._submit(), group="login-submit", exclusive=True)
