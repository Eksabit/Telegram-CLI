from __future__ import annotations

from collections.abc import Sequence

from rich.cells import cell_len
from rich.text import Text
from textual import events
from textual.widgets import Static

from .text_utils import fit_text
from .theme import theme_color


class KeyBar(Static):
    """Bottom function-key bar, like the one in Norton/Midnight Commander."""

    def __init__(
        self,
        items: Sequence[tuple[str, str]],
        id: str | None = None,
    ) -> None:
        super().__init__(id=id)
        self._items = list(items)

    def on_mount(self) -> None:
        self.refresh_theme()

    def on_resize(self, event: events.Resize) -> None:
        self._refresh()

    def set_items(self, items: Sequence[tuple[str, str]]) -> None:
        self._items = list(items)
        self._refresh()

    def refresh_theme(self) -> None:
        self._refresh()

    def _available_width(self) -> int:
        width = self.size.width if self.is_mounted else 0
        if width <= 0:
            try:
                width = max(1, self.app.size.width - 2)
            except Exception:
                width = 80
        return width

    def _refresh(self) -> None:
        key_background = theme_color(self, "tui-key-background")
        key_foreground = theme_color(self, "tui-key-foreground")
        label_foreground = theme_color(self, "tui-menu-foreground")
        available = self._available_width()

        rendered = Text()
        used = 0
        for key, label in self._items:
            key_text = Text(
                f" {key} ",
                style=f"bold {key_foreground} on {key_background}",
            )
            item_width = cell_len(f" {key} ") + 1 + cell_len(label)
            sep_width = 2 if rendered.plain else 0
            if used + sep_width + item_width > available:
                if rendered.plain:
                    break
                # First item is wider than the whole bar: trim its label.
                label_width = available - cell_len(f" {key} ") - 1
                if label_width <= 0:
                    break
                label = fit_text(label, label_width)
                item_width = cell_len(f" {key} ") + 1 + cell_len(label)
            if rendered.plain:
                rendered.append("  ", style=label_foreground)
                used += 2
            rendered.append_text(key_text)
            rendered.append(f" {label}", style=label_foreground)
            used += cell_len(f" {key} ") + 1 + cell_len(label)
        self.update(rendered)
