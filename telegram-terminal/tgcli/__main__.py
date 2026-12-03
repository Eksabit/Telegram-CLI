from __future__ import annotations

import argparse
import sys

from . import __version__


def main() -> None:
    parser = argparse.ArgumentParser(
        prog="tgcli",
        description="Terminal Telegram client built with Textual and Telethon.",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"tgcli {__version__}",
    )
    parser.add_argument(
        "--lang",
        choices=("ru", "en"),
        default=None,
        help="UI language (overrides settings.json for this run)",
    )
    parser.add_argument(
        "--session",
        metavar="PATH",
        default=None,
        help=(
            "Telethon session file to use (overrides SESSION_NAME; "
            "relative paths are resolved against the current directory)"
        ),
    )
    args = parser.parse_args()

    from .app import TgCliApp
    from .config import ConfigError

    try:
        TgCliApp(language=args.lang, session_path=args.session).run()
    except ConfigError as error:
        print(f"tgcli: {error}", file=sys.stderr)
        raise SystemExit(1) from error


if __name__ == "__main__":
    main()
