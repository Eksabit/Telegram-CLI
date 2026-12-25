"""Small terminal-width helpers shared by widgets."""

from __future__ import annotations

from rich.cells import cell_len


def fit_text(value: str, width: int) -> str:
    """Trim plain text to fit ``width`` terminal cells, adding an ellipsis."""
    value = value.strip()
    if width <= 0:
        return ""
    if cell_len(value) <= width:
        return value
    if width == 1:
        return "…"

    limit = width - 1
    used = 0
    chars: list[str] = []
    for char in value:
        char_width = cell_len(char)
        if used + char_width > limit:
            break
        chars.append(char)
        used += char_width
    return "".join(chars).rstrip() + "…"
