"""Helpers for using Textual theme colours inside Rich renderables."""

from __future__ import annotations

from typing import Any

from textual.dom import DOMNode

from ..themes import TUI_DEFAULTS


def _sanitize(value: Any, fallback: str) -> str:
    """Turn a Textual CSS value into something Rich can always parse."""
    if not isinstance(value, str):
        return fallback
    value = value.strip()
    if not value or value.startswith("auto"):
        return fallback
    # Rich doesn't understand the 8-digit #rrggbbaa form Textual uses.
    if value.startswith("#") and len(value) == 9:
        return value[:7]
    return value


def theme_color(widget: DOMNode, name: str, fallback: str | None = None) -> str:
    """Return a theme colour as a Rich-compatible string.

    ``name`` is either a Textual theme variable (without ``$``) such as
    ``primary`` or one of the custom ``tui-*`` variables.
    """
    default = fallback if fallback is not None else TUI_DEFAULTS.get(name, "default")
    try:
        variables = widget.app.theme_variables
    except Exception:
        return default
    return _sanitize(variables.get(name, default), default)
