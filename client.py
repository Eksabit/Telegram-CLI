#!/usr/bin/env python3
# client.py - Enhanced Terminal Telegram Messenger

import os
import sys
import platform
import asyncio
import pyfiglet
from dotenv import load_dotenv
from pyfiglet import Figlet
from colorama import Fore, Back, Style, init, just_fix_windows_console
from telethon import TelegramClient, events, types, errors
from telethon.tl.types import InputPeerUser, InputPeerChannel
from datetime import datetime
import textwrap
import shutil

# ====================== term-image ======================
try:
    from term_image.image import from_file
    TERM_IMAGE_AVAILABLE = True
except ImportError:
    TERM_IMAGE_AVAILABLE = False

# ====================== util functions ======================
def human_size(size_bytes):
    """Конвертация байтов в удобный формат"""
    for unit in ['B', 'KB', 'MB', 'GB']:
        if size_bytes < 1024:
            return f"{size_bytes:.1f}{unit}"
        size_bytes /= 1024
    return f"{size_bytes:.1f}TB"


async def save_media_to_file(message, path):
    """Скачивание медиа"""
    if not message.media:
        return None
    try:
        return await message.download_media(file=path)
    except Exception as e:
        print(Fore.RED + f"Ошибка скачивания: {e}" + Style.RESET_ALL)
        return None


# ====================== Основные настройки ======================
def clear_terminal():
    if os.name == 'nt':
        os.system('cls')
    else:
        os.system('clear')
    print("\033[2J\033[H", end="")
    sys.stdout.flush()


def set_terminal_title(title: str):
    print(f"\033]0;{title}\007", end="", flush=True)


# Инициализация
init(autoreset=True)
just_fix_windows_console()

load_dotenv()
API_ID = int(os.getenv("API_ID") or 0)
API_HASH = os.getenv("API_HASH")
SESSION = os.getenv("SESSION_NAME", "session")

if not API_ID or not API_HASH:
    print(Fore.RED + "Заполните .env файл: API_ID и API_HASH" + Style.RESET_ALL)
    raise SystemExit(1)

client = TelegramClient(SESSION, API_ID, API_HASH)

# Глобальные переменные
current_peer = None
lang = "ru"
live_mode = False
terminal_width = shutil.get_terminal_size((80, 20)).columns

# ====================== Локализация ======================
PROMPTS = {
    "ru": {
        "prompt": Fore.CYAN + "tg> " + Style.RESET_ALL,
        "help": """Доступные команды:
help      — показать справку
me        — информация о себе
dialogs   — список чатов
select <num> — выбрать чат
history [n] — последние n сообщений (по умолчанию 20)
live      — включить/выключить live-режим
sendfile <path> — отправить файл
download <msg_id> <path> — скачать медиа
image <msg_id> — скачать и показать картинку в терминале
clean     — очистить текущий чат (свои + сервисные сообщения)
lang      — переключить язык (ru/en)
exit / quit — выход""",
        "no_peer": "Чат не выбран. Используйте dialogs → select <num>",
        "no_msgs": "Сообщений нет.",
        "selected": "Выбран чат:",
        "live_on": "Live-режим включён",
        "live_off": "Live-режим выключен",
    },
    "en": {
        "prompt": Fore.CYAN + "tg> " + Style.RESET_ALL,
        "help": """Available commands:
help      — show this help
me        — current user info
dialogs   — list chats
select <num> — select chat
history [n] — last n messages
live      — toggle live mode
sendfile <path> — send file
download <msg_id> <path> — download media
image <msg_id> — download and show image in terminal
clean     — clean current chat (own + service messages)
lang      — toggle language
exit / quit — quit""",
        "no_peer": "No chat selected. Use dialogs and select <num>",
        "no_msgs": "No messages.",
        "selected": "Selected chat:",
        "live_on": "Live mode enabled",
        "live_off": "Live mode disabled",
    }
}

# ====================== Вспомогательные функции ======================
def wrap_text(text, width):
    return "\n".join(textwrap.wrap(text, width=width - 4))


def print_bubble(message, is_outgoing=False, sender_name="?", timestamp="", msg_id="", media_info=""):
    border_color = Fore.GREEN if is_outgoing else Fore.BLUE
    text_color = Fore.WHITE if is_outgoing else Fore.YELLOW
    max_width = terminal_width - 10

    wrapped = wrap_text(message or "", max_width)
    lines = wrapped.split("\n")
    bubble_width = max((len(line) for line in lines), default=0) + 4

    header = f"{border_color}┌─ {timestamp} ─ [{msg_id}] {sender_name} {'(You)' if is_outgoing else ''}"
    if media_info:
        header += f" {media_info}"
    print(header + Style.RESET_ALL)

    for line in lines:
        print(border_color + "│ " + text_color + line.ljust(bubble_width-2) + border_color + " │" + Style.RESET_ALL)

    print(border_color + "└" + "─" * (bubble_width + 2) + Style.RESET_ALL)


async def show_image(msg_id):
    """Скачать и показать изображение в терминале"""
    if not TERM_IMAGE_AVAILABLE:
        print(Fore.RED + "term-image не установлена. Установите: pip install term-image" + Style.RESET_ALL)
        return
    if not current_peer:
        print(Fore.RED + PROMPTS[lang]["no_peer"] + Style.RESET_ALL)
        return

    msgs = await client.get_messages(current_peer, ids=[msg_id])
    if not msgs or not msgs[0].media:
        print(Fore.RED + "Изображение не найдено" + Style.RESET_ALL)
        return

    try:
        path = await msgs[0].download_media(file=f"temp_image_{msg_id}")
        if path:
            print(Fore.GREEN + f"Показываю изображение {msg_id}..." + Style.RESET_ALL)
            img = from_file(path)
            img.draw()
            # Опционально удалить после просмотра
            # os.remove(path)
    except Exception as e:
        print(Fore.RED + f"Ошибка отображения: {e}" + Style.RESET_ALL)


async def clean_chat(entity, limit=200):
    """Очистка чата от своих и сервисных сообщений"""
    print(Fore.YELLOW + "Очистка чата..." + Style.RESET_ALL)
    count = 0
    async for msg in client.iter_messages(entity, limit=limit):
        if msg.out or msg.action:  # свои сообщения или сервисные
            try:
                await msg.delete()
                count += 1
            except:
                pass
    print(Fore.GREEN + f"Удалено {count} сообщений" + Style.RESET_ALL)


# ====================== Обработчик новых сообщений ======================
@client.on(events.NewMessage)
async def realtime_handler(event):
    global current_peer
    if event.out:
        return

    sender = await event.get_sender()
    name = sender.first_name or (f"@{sender.username}" if sender and sender.username else "Unknown")
    when = event.date.strftime("%H:%M:%S")
    text = event.message.message or ""
    media_info = " [📎 MEDIA]" if event.message.media else ""

    if current_peer and event.chat_id == getattr(current_peer, 'id', None):
        print("\r\033[K", end="", flush=True)
        print_bubble(text, is_outgoing=False, sender_name=name,
                    timestamp=when, msg_id=event.id, media_info=media_info)
        print(PROMPTS[lang]["prompt"], end="", flush=True)
    elif live_mode:
        chat = await event.get_chat()
        chat_name = getattr(chat, 'title', None) or name
        print(Fore.MAGENTA + f"\n[Новое] {chat_name}: {text[:70]}{'...' if len(text)>70 else ''}{media_info}" + Style.RESET_ALL)


# ====================== Основной цикл ======================
async def interactive_loop():
    global current_peer, lang, live_mode, terminal_width

    print(Fore.YELLOW + "Telegram Terminal Messenger (Enhanced Edition). help — справка." + Style.RESET_ALL)

    while True:
        try:
            cmd = input(PROMPTS[lang]["prompt"]).strip()
        except (EOFError, KeyboardInterrupt):
            print()
            break
        if not cmd:
            continue

        parts = cmd.split(maxsplit=1)
        c = parts[0].lower()
        arg = parts[1] if len(parts) > 1 else ""

        if c == "help":
            clear_terminal()
            print(Fore.GREEN + pyfiglet.figlet_format("  HELP", font="doom") + Style.RESET_ALL)
            print(PROMPTS[lang]["help"])

        elif c == "lang":
            lang = "en" if lang == "ru" else "ru"
            print(Fore.GREEN + f"Язык изменён на: {lang}" + Style.RESET_ALL)

        elif c == "me":
            me = await client.get_me()
            print(Fore.CYAN + f"{me.first_name} @{me.username} (id={me.id})" + Style.RESET_ALL)

        elif c == "dialogs":
            print(Fore.MAGENTA + "Загрузка списка чатов..." + Style.RESET_ALL)
            dialogs = []
            async for dialog in client.iter_dialogs(limit=30):
                dialogs.append(dialog)
                name = dialog.name or "Без названия"
                typ = "Channel" if dialog.is_channel else "Group" if dialog.is_group else "User"
                print(Fore.CYAN + f"{len(dialogs)}. {name} ({typ}) — {dialog.id}" + Style.RESET_ALL)

        elif c == "select":
            if not arg:
                print(Fore.RED + "Использование: select <номер>" + Style.RESET_ALL)
                continue
            try:
                idx = int(arg) - 1
                dialogs = []
                async for d in client.iter_dialogs(limit=50):
                    dialogs.append(d)
                if 0 <= idx < len(dialogs):
                    current_peer = dialogs[idx].entity
                    name = dialogs[idx].name or "Без названия"
                    print(Fore.GREEN + PROMPTS[lang]["selected"], name + Style.RESET_ALL)
                    set_terminal_title(f"TG — {name}")
                else:
                    print(Fore.RED + "Неверный номер" + Style.RESET_ALL)
            except:
                print(Fore.RED + "Ошибка при выборе чата" + Style.RESET_ALL)

        elif c == "history":
            if not current_peer:
                print(Fore.RED + PROMPTS[lang]["no_peer"] + Style.RESET_ALL)
                continue
            n = int(arg) if arg.isdigit() else 20
            msgs = await client.get_messages(current_peer, limit=n)
            if not msgs:
                print(Fore.RED + PROMPTS[lang]["no_msgs"] + Style.RESET_ALL)
                continue
            print(Fore.MAGENTA + f"Последние {n} сообщений:" + Style.RESET_ALL)
            for m in reversed(msgs):
                sender = await m.get_sender() if m.sender_id else None
                who = sender.first_name if sender else "Unknown"
                when = m.date.strftime("%H:%M:%S")
                media_info = f"[MEDIA]" if m.media else ""
                print_bubble(m.message, is_outgoing=m.out, sender_name=who,
                            timestamp=when, msg_id=m.id, media_info=media_info)

        elif c == "live":
            live_mode = not live_mode
            print(Fore.GREEN + (PROMPTS[lang]["live_on"] if live_mode else PROMPTS[lang]["live_off"]) + Style.RESET_ALL)

        elif c == "sendfile":
            if not current_peer:
                print(Fore.RED + PROMPTS[lang]["no_peer"] + Style.RESET_ALL)
                continue
            path = arg.strip('"\'')
            if os.path.exists(path):
                await client.send_file(current_peer, path)
                print(Fore.GREEN + "Файл отправлен" + Style.RESET_ALL)
            else:
                print(Fore.RED + "Файл не найден" + Style.RESET_ALL)

        elif c == "download":
            if not current_peer or not arg:
                print(Fore.RED + "download <msg_id> <путь>" + Style.RESET_ALL)
                continue
            try:
                mid, path = arg.split(maxsplit=1)
                msgs = await client.get_messages(current_peer, ids=[int(mid)])
                if msgs and msgs[0].media:
                    await save_media_to_file(msgs[0], path.strip('"\''))
                    print(Fore.GREEN + f"Сохранено в {path}" + Style.RESET_ALL)
            except:
                print(Fore.RED + "Ошибка скачивания" + Style.RESET_ALL)

        elif c == "image":
            if arg.isdigit():
                await show_image(int(arg))
            else:
                print(Fore.RED + "image <msg_id>" + Style.RESET_ALL)

        elif c == "clean":
            if not current_peer:
                print(Fore.RED + PROMPTS[lang]["no_peer"] + Style.RESET_ALL)
            else:
                await clean_chat(current_peer)

        elif c in ["exit", "quit"]:
            break

        else:
            # Отправка обычного сообщения
            if not current_peer:
                print(Fore.RED + PROMPTS[lang]["no_peer"] + Style.RESET_ALL)
                continue
            sent = await client.send_message(current_peer, cmd)
            me = await client.get_me()
            print_bubble(cmd, is_outgoing=True, sender_name=me.first_name or "You",
                        timestamp=datetime.now().strftime("%H:%M:%S"), msg_id=sent.id)


async def main():
    await client.start()
    clear_terminal()
    set_terminal_title("Telegram Terminal Messenger")

    print(Fore.GREEN + pyfiglet.figlet_format("   TG CLI", font="slant") + Style.RESET_ALL)
    print(Fore.CYAN + "Авторизация успешна. Добро пожаловать!" + Style.RESET_ALL)

    await interactive_loop()
    await client.disconnect()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print(Fore.YELLOW + "\nВыход..." + Style.RESET_ALL)
    except Exception as e:
        print(Fore.RED + f"Критическая ошибка: {e}" + Style.RESET_ALL)