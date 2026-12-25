"""Tiny localization layer for TG CLI."""

from __future__ import annotations

from typing import Any

STRINGS: dict[str, dict[str, str]] = {
    "ru": {
        "connecting": "Подключение к Telegram…",
        "connected": "Подключено",
        "disconnected": "Нет соединения",
        "login_phone": "Введите номер телефона",
        "login_phone_placeholder": "+7 999 123-45-67",
        "login_code": "Введите код из Telegram",
        "login_code_placeholder": "Код",
        "login_password": "Введите пароль двухфакторной аутентификации",
        "login_password_placeholder": "Пароль",
        "login_continue": "Продолжить",
        "login_sending": "Отправка…",
        "login_code_sent": "Код отправлен. Проверьте Telegram.",
        "login_invalid_phone": "Введите номер телефона",
        "login_invalid_code": "Введите код из Telegram",
        "login_invalid_password": "Введите пароль",
        "login_wait_connect": "Дождитесь подключения к Telegram…",
        "login_connect_failed": "Не удалось подключиться к Telegram. Проверьте сеть и нажмите F5, чтобы повторить.",
        "login_request_timeout": "Telegram не отвечает. Проверьте сеть и нажмите F5, чтобы повторить.",
        "login_title": "TG CLI",
        "login_caption": "Терминальный клиент Telegram",
        "login_border": "Вход",
        "login_retry": "Повторить",
        "chats": "Чаты",
        "key_search": "Поиск",
        "panel_messages": "Сообщения",
        "panel_input": "Ввод",
        "search_placeholder": "Поиск чатов…",
        "no_chats": "Чатов нет",
        "no_search_results": "Ничего не найдено",
        "no_chat_selected": "Выберите чат",
        "no_messages": "Сообщений нет",
        "loading_chats": "Загрузка чатов…",
        "loading_history": "Загрузка сообщений…",
        "load_older": "Загрузить ещё",
        "send_placeholder": "Введите сообщение…",
        "send_placeholder_disabled": "Сначала выберите чат",
        "composer_hint": "Enter — отправить · Shift+Enter — новая строка",
        "sending": "Отправка…",
        "you": "Вы",
        "today": "Сегодня",
        "yesterday": "Вчера",
        "unread": "непрочитанных",
        "online": "в сети",
        "offline": "не в сети",
        "chat_user": "личный чат",
        "chat_group": "группа",
        "chat_channel": "канал",
        "chat_bot": "бот",
        "service_message": "сервисное сообщение",
        "service_add_user": "добавил(а) участника",
        "service_joined_by_link": "присоединился(ась) по ссылке",
        "service_delete_user": "удалил(а) участника",
        "service_chat_create": "создал(а) группу",
        "service_chat_edit_title": "изменил(а) название чата",
        "service_chat_edit_photo": "обновил(а) фото чата",
        "service_chat_delete_photo": "удалил(а) фото чата",
        "service_pin_message": "закрепил(а) сообщение",
        "service_channel_create": "канал создан",
        "service_channel_migrate": "канал перенесён",
        "service_chat_migrate": "группа преобразована в канал",
        "media_photo": "📷 Фото",
        "media_video": "🎬 Видео",
        "media_audio": "🎵 Аудио",
        "media_voice": "🎤 Голосовое",
        "media_document": "📄 Документ",
        "media_sticker": "🙂 Стикер",
        "media_other": "📎 Вложение",
        "edited": "(изм.)",
        "new_message": "Новое сообщение",
        "error": "Ошибка",
        "error_no_peer": "Чат не выбран",
        "error_send": "Не удалось отправить сообщение",
        "error_bad_phone": "Неверный номер телефона",
        "error_bad_code": "Неверный код подтверждения",
        "error_code_expired": "Код подтверждения истёк",
        "error_bad_password": "Неверный пароль двухфакторной аутентификации",
        "error_session_invalid": "Сессия недействительна. Удалите файл сессии и войдите заново",
        "error_session_locked": (
            "Файл сессии занят другим процессом. Закройте второй экземпляр tgcli "
            "и повторите попытку."
        ),
        "error_request_code_first": "Сначала запросите код подтверждения",
        "error_password_needed": "Требуется пароль двухфакторной аутентификации",
        "error_me_unavailable": "Не удалось получить данные пользователя",
        "error_no_connection": (
            "Нет соединения с Telegram. Проверьте сеть, VPN или прокси "
            "и повторите попытку."
        ),
        "error_rpc": "Ошибка Telegram: {error}",
        "flood_wait": "Слишком много запросов. Подождите {seconds} сек.",
        "help_title": "Помощь",
        "help_text": (
            "Навигация\n"
            "  Tab / Shift+Tab   переключение панелей\n"
            "  ↑ / ↓ или j / k   выбор чата в списке\n"
            "  Enter             открыть чат / отправить\n"
            "  Shift+Enter       новая строка в поле ввода\n"
            "  Esc               закрыть окно\n\n"
            "Действия\n"
            "  F1                помощь\n"
            "  F2                фокус на список чатов\n"
            "  F3                фокус на поле ввода\n"
            "  F5 / Ctrl+R       обновить чаты (открытый чат сохраняется)\n"
            "  F6 / Ctrl+F       поиск чатов\n"
            "  F10 / Ctrl+Q      выход\n"
            "  Ctrl+P            командная палитра\n\n"
            "Подсказки\n"
            "  • у каждого чата свой черновик сообщения\n"
            "  • сообщения отправляются по очереди\n"
            "  • на экране входа F5 повторяет подключение\n"
            "  • Ctrl+P → Theme меняет тему интерфейса"
        ),
        "close": "Закрыть",
        "reload": "Обновить",
        "quit": "Выход",
        "status_hint": "Ctrl+P — команды",
        "connection_lost": "Соединение потеряно",
    },
    "en": {
        "connecting": "Connecting to Telegram…",
        "connected": "Connected",
        "disconnected": "Disconnected",
        "login_phone": "Enter your phone number",
        "login_phone_placeholder": "+1 555 123-4567",
        "login_code": "Enter the code from Telegram",
        "login_code_placeholder": "Code",
        "login_password": "Enter your two-factor password",
        "login_password_placeholder": "Password",
        "login_continue": "Continue",
        "login_sending": "Sending…",
        "login_code_sent": "Code sent. Check Telegram.",
        "login_invalid_phone": "Enter a phone number",
        "login_invalid_code": "Enter the code from Telegram",
        "login_invalid_password": "Enter your password",
        "login_wait_connect": "Waiting for the Telegram connection…",
        "login_connect_failed": "Could not connect to Telegram. Check your network and press F5 to retry.",
        "login_request_timeout": "Telegram is not responding. Check your network and press F5 to retry.",
        "login_title": "TG CLI",
        "login_caption": "Terminal Telegram client",
        "login_border": "Login",
        "login_retry": "Retry",
        "chats": "Chats",
        "key_search": "Search",
        "panel_messages": "Messages",
        "panel_input": "Input",
        "search_placeholder": "Search chats…",
        "no_chats": "No chats",
        "no_search_results": "Nothing found",
        "no_chat_selected": "Select a chat",
        "no_messages": "No messages",
        "loading_chats": "Loading chats…",
        "loading_history": "Loading messages…",
        "load_older": "Load older",
        "send_placeholder": "Type a message…",
        "send_placeholder_disabled": "Select a chat first",
        "composer_hint": "Enter — send · Shift+Enter — new line",
        "sending": "Sending…",
        "you": "You",
        "today": "Today",
        "yesterday": "Yesterday",
        "unread": "unread",
        "online": "online",
        "offline": "offline",
        "chat_user": "private chat",
        "chat_group": "group",
        "chat_channel": "channel",
        "chat_bot": "bot",
        "service_message": "service message",
        "service_add_user": "added a member",
        "service_joined_by_link": "joined via link",
        "service_delete_user": "removed a member",
        "service_chat_create": "created the group",
        "service_chat_edit_title": "changed the chat title",
        "service_chat_edit_photo": "updated the chat photo",
        "service_chat_delete_photo": "removed the chat photo",
        "service_pin_message": "pinned a message",
        "service_channel_create": "channel created",
        "service_channel_migrate": "channel migrated",
        "service_chat_migrate": "group upgraded to a channel",
        "media_photo": "📷 Photo",
        "media_video": "🎬 Video",
        "media_audio": "🎵 Audio",
        "media_voice": "🎤 Voice",
        "media_document": "📄 Document",
        "media_sticker": "🙂 Sticker",
        "media_other": "📎 Attachment",
        "edited": "(edited)",
        "new_message": "New message",
        "error": "Error",
        "error_no_peer": "No chat selected",
        "error_send": "Could not send the message",
        "error_bad_phone": "Invalid phone number",
        "error_bad_code": "Invalid confirmation code",
        "error_code_expired": "Confirmation code expired",
        "error_bad_password": "Invalid two-factor authentication password",
        "error_session_invalid": "Session is invalid. Delete the session file and sign in again",
        "error_session_locked": (
            "The session file is locked by another process. Close the second "
            "tgcli instance and try again."
        ),
        "error_request_code_first": "Request a confirmation code first",
        "error_password_needed": "Two-factor authentication password required",
        "error_me_unavailable": "Could not load user profile",
        "error_no_connection": (
            "No connection to Telegram. Check your network, VPN or proxy "
            "and try again."
        ),
        "error_rpc": "Telegram error: {error}",
        "flood_wait": "Too many requests. Wait {seconds} sec.",
        "help_title": "Help",
        "help_text": (
            "Navigation\n"
            "  Tab / Shift+Tab   switch panes\n"
            "  ↑ / ↓ or j / k    select chat in the list\n"
            "  Enter             open chat / send\n"
            "  Shift+Enter       new line in the composer\n"
            "  Esc               close window\n\n"
            "Actions\n"
            "  F1                help\n"
            "  F2                focus chat list\n"
            "  F3                focus message input\n"
            "  F5 / Ctrl+R       reload chats (keeps the open chat)\n"
            "  F6 / Ctrl+F       search chats\n"
            "  F10 / Ctrl+Q      quit\n"
            "  Ctrl+P            command palette\n\n"
            "Tips\n"
            "  • each chat keeps its own message draft\n"
            "  • messages are sent one by one in order\n"
            "  • F5 on the login screen retries the connection\n"
            "  • Ctrl+P → Theme switches the interface theme"
        ),
        "close": "Close",
        "reload": "Reload",
        "quit": "Quit",
        "status_hint": "Ctrl+P — commands",
        "connection_lost": "Connection lost",
    },
}


class I18N:
    """Callable translator: ``t("key")`` or ``t("flood_wait", seconds=5)``."""

    def __init__(self, language: str = "ru") -> None:
        self.language = language if language in STRINGS else "ru"

    def __call__(self, key: str, **kwargs: Any) -> str:
        table = STRINGS.get(self.language, STRINGS["ru"])
        value = table.get(key) or STRINGS["ru"].get(key, key)
        if kwargs:
            try:
                return value.format(**kwargs)
            except (KeyError, IndexError):
                return value
        return value
