"""Custom Textual themes for the classic TUI look.

The stylesheet uses Textual's theme variables, so switching the theme (for
example from the ``Ctrl+P`` command palette) re-colours the whole interface.
These themes provide TUI-flavoured presets on top of Textual's built-in ones.
"""

from __future__ import annotations

from textual.theme import Theme

from .config import DEFAULT_THEME

#: Variables understood by ``app.tcss`` and by the Rich-rendered widgets.
#: They also act as fallbacks for built-in Textual themes, which don't define
#: the ``tui-*`` names.
TUI_DEFAULTS: dict[str, str] = {
    "tui-panel": "#0000aa",
    "tui-frame": "#00aaaa",
    "tui-title": "#ffff55",
    "tui-subtitle": "#00ffff",
    "tui-menu-background": "#00aaaa",
    "tui-menu-foreground": "#000000",
    "tui-menu-hotkey": "#ffff55",
    "tui-key-background": "#ffffff",
    "tui-key-foreground": "#0000aa",
    "tui-selection-background": "#00aaaa",
    "tui-selection-foreground": "#000000",
    "tui-badge-background": "#aa0000",
    "tui-badge-foreground": "#ffffff",
    "tui-sender-in": "#00ffff",
    "tui-sender-out": "#00ff00",
    "tui-muted": "#808080",
}


def _variables(
    *,
    background: str,
    primary: str,
    secondary: str,
    accent: str,
    foreground: str,
    muted: str,
    key_background: str,
    badge_background: str = "#aa0000",
    badge_foreground: str = "#ffffff",
    sender_in: str | None = None,
    sender_out: str = "#00ff00",
) -> dict[str, str]:
    """Theme variables shared by the stylesheet and Rich renderables."""
    return {
        # Override Textual's "auto" text colours with concrete values so they
        # can be passed to Rich without any extra conversion.
        "text": foreground,
        "text-muted": muted,
        "text-disabled": muted,
        "foreground-muted": muted,
        # Widget defaults.
        "button-color-foreground": background,
        "button-focus-text-style": "bold",
        "block-cursor-background": primary,
        "block-cursor-foreground": background,
        "block-cursor-text-style": "bold",
        "block-cursor-blurred-background": primary,
        "block-cursor-blurred-foreground": foreground,
        "block-cursor-blurred-text-style": "none",
        "input-selection-background": primary,
        "input-selection-foreground": background,
        "footer-background": primary,
        "footer-foreground": background,
        "footer-key-foreground": accent,
        "border": primary,
        "border-blurred": secondary,
        # Classic TUI palette.
        "tui-panel": background,
        "tui-frame": primary,
        "tui-title": accent,
        "tui-subtitle": secondary,
        "tui-menu-background": primary,
        "tui-menu-foreground": background,
        "tui-menu-hotkey": accent,
        "tui-key-background": key_background,
        "tui-key-foreground": background,
        "tui-selection-background": primary,
        "tui-selection-foreground": background,
        "tui-badge-background": badge_background,
        "tui-badge-foreground": badge_foreground,
        "tui-sender-in": sender_in or secondary,
        "tui-sender-out": sender_out,
        "tui-muted": muted,
    }


TG_CLASSIC = Theme(
    name=DEFAULT_THEME,
    primary="#00aaaa",
    secondary="#00ffff",
    accent="#ffff55",
    warning="#ffff55",
    error="#aa0000",
    success="#00ff00",
    foreground="#c0c0c0",
    background="#0000aa",
    surface="#0000aa",
    panel="#0000aa",
    dark=True,
    variables=_variables(
        background="#0000aa",
        primary="#00aaaa",
        secondary="#00ffff",
        accent="#ffff55",
        foreground="#c0c0c0",
        muted="#808080",
        key_background="#ffffff",
    ),
)

TG_MIDNIGHT = Theme(
    name="tg-midnight",
    primary="#00aaff",
    secondary="#00ffff",
    accent="#ffd75f",
    warning="#ffaa00",
    error="#ff5555",
    success="#00ff88",
    foreground="#d0d0e0",
    background="#050510",
    surface="#0a0a18",
    panel="#101024",
    dark=True,
    variables=_variables(
        background="#050510",
        primary="#00aaff",
        secondary="#00ffff",
        accent="#ffd75f",
        foreground="#d0d0e0",
        muted="#6a6a88",
        key_background="#d0d0e0",
        badge_background="#aa2222",
        sender_in="#00ffff",
        sender_out="#00ff88",
    ),
)

TG_AMBER = Theme(
    name="tg-amber",
    primary="#ffb000",
    secondary="#ffd75f",
    accent="#ffff00",
    warning="#ffb000",
    error="#ff5555",
    success="#aaff00",
    foreground="#ffcc66",
    background="#0a0700",
    surface="#140d00",
    panel="#1e1400",
    dark=True,
    variables=_variables(
        background="#0a0700",
        primary="#ffb000",
        secondary="#ffd75f",
        accent="#ffff00",
        foreground="#ffcc66",
        muted="#8a6a30",
        key_background="#ffcc66",
        badge_background="#aa3300",
        sender_in="#ffd75f",
        sender_out="#aaff00",
    ),
)

TG_PAPER = Theme(
    name="tg-paper",
    primary="#004f8a",
    secondary="#007777",
    accent="#a65d00",
    warning="#a65d00",
    error="#aa0000",
    success="#2f7d32",
    foreground="#1e1e1e",
    background="#e8e4d8",
    surface="#f4f0e4",
    panel="#dcd6c4",
    dark=False,
    variables=_variables(
        background="#e8e4d8",
        primary="#004f8a",
        secondary="#007777",
        accent="#a65d00",
        foreground="#1e1e1e",
        muted="#6b675c",
        key_background="#1e1e1e",
        badge_background="#aa0000",
        sender_in="#007777",
        sender_out="#2f7d32",
    ),
)

THEMES = (TG_CLASSIC, TG_MIDNIGHT, TG_AMBER, TG_PAPER)


def tui_defaults(theme: Theme) -> dict[str, str]:
    """Derive ``tui-*`` fallbacks for themes that don't define them.

    Built-in Textual themes are also selectable from the palette. Mapping their
    standard colours onto the TUI variables keeps the classic layout looking
    consistent instead of falling back to hard-coded blue.
    """
    primary = theme.primary or TUI_DEFAULTS["tui-frame"]
    secondary = theme.secondary or primary
    accent = theme.accent or primary
    background = theme.background or TUI_DEFAULTS["tui-panel"]
    foreground = theme.foreground or TUI_DEFAULTS["tui-key-background"]
    error = theme.error or TUI_DEFAULTS["tui-badge-background"]
    success = theme.success or TUI_DEFAULTS["tui-sender-out"]

    return {
        **TUI_DEFAULTS,
        "tui-panel": background,
        "tui-frame": primary,
        "tui-title": accent,
        "tui-subtitle": secondary,
        "tui-menu-background": primary,
        "tui-menu-foreground": background,
        "tui-menu-hotkey": accent,
        "tui-key-background": foreground,
        "tui-key-foreground": background,
        "tui-selection-background": primary,
        "tui-selection-foreground": background,
        "tui-badge-background": error,
        "tui-sender-in": secondary,
        "tui-sender-out": success,
    }

