from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path

from tgcli.telegram.models import (
    Chat,
    ChatKind,
    Message,
    MediaKind,
    format_chat_time,
    format_date_label,
)


def _t(key: str) -> str:
    return {"today": "Сегодня", "yesterday": "Вчера"}.get(key, key)


def test_chat_initials() -> None:
    assert Chat(1, "Иван Петров", ChatKind.USER).initials == "ИП"
    assert Chat(1, "Работа", ChatKind.GROUP).initials == "РА"
    assert Chat(1, "", ChatKind.USER).initials == "?"


def test_chat_sort_pinned_first() -> None:
    now = datetime.now()
    pinned = Chat(1, "Pinned", ChatKind.USER, pinned=True, last_date=now - timedelta(days=1))
    recent = Chat(2, "Recent", ChatKind.USER, last_date=now)
    old = Chat(3, "Old", ChatKind.USER, last_date=now - timedelta(days=3))
    ordered = sorted([old, recent, pinned], key=lambda chat: chat.sort_key)
    assert [chat.id for chat in ordered] == [1, 2, 3]


def test_message_preview() -> None:
    message = Message(1, "hello\nworld", False, datetime.now())
    assert message.preview_text(20) == "hello world"
    media = Message(2, "", False, datetime.now(), media=MediaKind.PHOTO)
    assert media.preview_text() == "📷"
    service = Message(
        3,
        "",
        False,
        datetime.now(),
        service=True,
        service_action="MessageActionPinMessage",
    )
    labels = {"service_pin_message": "pinned a message"}
    assert service.preview_text(t=labels.get) == "pinned a message"
    assert service.service_label(labels.get) == "pinned a message"


def test_date_formatting() -> None:
    now = datetime.now()
    assert format_date_label(now, _t) == "Сегодня"
    yesterday = now - timedelta(days=1)
    assert format_date_label(yesterday, _t) == "Вчера"
    assert format_chat_time(now, _t) == now.strftime("%H:%M")


def test_i18n_languages_have_same_keys() -> None:
    from tgcli.i18n import STRINGS

    assert set(STRINGS["ru"]) == set(STRINGS["en"])
    assert all(STRINGS["ru"].values())
    assert all(STRINGS["en"].values())


def test_fit_text_handles_terminal_cell_widths() -> None:
    from tgcli.widgets.text_utils import fit_text

    assert fit_text("short", 10) == "short"
    assert fit_text("abcdef", 4) == "abc…"
    assert fit_text("小明小明", 5) == "小明…"
    assert fit_text("abc", 1) == "…"
