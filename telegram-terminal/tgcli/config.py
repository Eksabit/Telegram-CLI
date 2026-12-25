"""Configuration, paths and settings for TG CLI."""

from __future__ import annotations

import json
import logging
import os
from dataclasses import asdict, dataclass, field
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any

from dotenv import dotenv_values
from platformdirs import user_config_dir, user_log_dir

logger = logging.getLogger("tgcli.config")

APP_NAME = "tgcli"

#: Theme used on first launch and after migrating older settings.
DEFAULT_THEME = "tg-classic"

#: Bumped whenever persisted settings need a one-off migration.
SETTINGS_VERSION = 1


class ConfigError(RuntimeError):
    """Raised when the app cannot be configured."""


@dataclass
class Settings:
    """User settings persisted between runs."""

    language: str = "ru"
    theme: str = DEFAULT_THEME
    last_chat_id: int | None = None
    download_dir: str = field(default_factory=lambda: str(Path.home() / "Downloads"))
    version: int = SETTINGS_VERSION

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Settings":
        defaults = cls()
        known = {name for name in cls.__dataclass_fields__}
        values = {key: value for key, value in data.items() if key in known}

        # Invalid JSON types should never break the UI on startup.
        raw_version = values.get("version", 0)
        if isinstance(raw_version, bool) or not isinstance(raw_version, int):
            raw_version = 0
        if isinstance(values.get("language"), str):
            values["language"] = values["language"].strip() or defaults.language
        else:
            values.pop("language", None)
        if isinstance(values.get("theme"), str):
            values["theme"] = values["theme"].strip() or defaults.theme
        else:
            values.pop("theme", None)
        if not isinstance(values.get("download_dir"), str):
            values.pop("download_dir", None)
        last_chat_id = values.get("last_chat_id")
        if last_chat_id is not None and (
            isinstance(last_chat_id, bool) or not isinstance(last_chat_id, int)
        ):
            values.pop("last_chat_id", None)

        # Settings written before theme support used Textual's default dark
        # theme, which clashed with the classic blue TUI. Treat that value as
        # "not chosen yet" and switch those users to the classic theme once.
        if raw_version < SETTINGS_VERSION:
            if values.get("theme") in (None, "textual-dark"):
                values["theme"] = DEFAULT_THEME
        values["version"] = SETTINGS_VERSION

        return cls(**values)


@dataclass
class Config:
    api_id: int
    api_hash: str
    session_path: Path
    env_path: Path | None
    settings: Settings
    settings_path: Path
    log_dir: Path
    project_root: Path | None

    def save_settings(self) -> None:
        _atomic_write_text(
            self.settings_path,
            json.dumps(asdict(self.settings), ensure_ascii=False, indent=2),
        )


def _atomic_write_text(path: Path, text: str) -> None:
    """Write a small config file atomically so a crash cannot corrupt it."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    try:
        tmp_path.write_text(text, encoding="utf-8")
        os.replace(tmp_path, path)
    except BaseException:
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass
        raise


def _candidate_dirs() -> list[Path]:
    package_dir = Path(__file__).resolve().parent
    candidates = [
        Path.cwd(),
        package_dir,
        package_dir.parent,
        package_dir.parent.parent,
        Path.home(),
    ]
    unique: list[Path] = []
    for candidate in candidates:
        try:
            resolved = candidate.resolve()
        except OSError:
            continue
        if resolved not in unique:
            unique.append(resolved)
    return unique


def find_env_file() -> Path | None:
    """Look for a .env file near the working directory or the package itself."""
    seen: set[Path] = set()
    for start in _candidate_dirs():
        for directory in (start, *start.parents):
            env_path = directory / ".env"
            if env_path in seen:
                continue
            seen.add(env_path)
            if env_path.is_file():
                return env_path
    return None


def load_settings(path: Path) -> Settings:
    if not path.is_file():
        return Settings()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        logger.warning("could not read settings file %s; using defaults", path)
        return Settings()
    if not isinstance(data, dict):
        logger.warning("settings file %s does not contain an object; using defaults", path)
        return Settings()
    raw_version = data.get("version", 0)
    if isinstance(raw_version, bool) or not isinstance(raw_version, int):
        raw_version = 0
    settings = Settings.from_dict(data)
    if raw_version < SETTINGS_VERSION:
        # Persist the migration so the next launch doesn't repeat it.
        try:
            _atomic_write_text(
                path,
                json.dumps(asdict(settings), ensure_ascii=False, indent=2),
            )
        except OSError:
            logger.debug("could not persist settings migration", exc_info=True)
    return settings


def _resolve_session_path(value: str | Path, base_dir: Path) -> Path:
    """Turn a session name/path into an absolute ``*.session`` path."""
    session_path = Path(value).expanduser()
    if not session_path.is_absolute():
        session_path = base_dir / session_path
    if not session_path.name.endswith(".session"):
        session_path = session_path.with_name(f"{session_path.name}.session")
    return session_path


def load_config(
    env_path: Path | None = None,
    session_path: str | Path | None = None,
) -> Config:
    """Build application config from environment and .env file.

    ``session_path`` explicitly selects the Telethon session file and takes
    precedence over ``SESSION_NAME``. Relative paths are resolved against the
    current working directory; relative ``SESSION_NAME`` values are resolved
    against the directory containing the ``.env`` file.
    """
    resolved_env = Path(env_path).expanduser().resolve() if env_path else find_env_file()
    values = dotenv_values(resolved_env) if resolved_env else {}

    def get(key: str) -> str | None:
        value = os.environ.get(key)
        if value and value.strip():
            return value.strip()
        value = values.get(key)
        return value.strip() if isinstance(value, str) and value.strip() else None

    api_id_raw = get("API_ID")
    api_hash = get("API_HASH")
    if not api_id_raw or not api_hash:
        raise ConfigError(
            "Не найдены API_ID и API_HASH. Создайте .env в корне проекта:\n"
            "API_ID=...\nAPI_HASH=...\nSESSION_NAME=session"
        )

    try:
        api_id = int(api_id_raw)
    except ValueError as exc:
        raise ConfigError("API_ID должен быть числом") from exc
    if api_id <= 0:
        raise ConfigError("API_ID должен быть положительным числом")

    session_name = get("SESSION_NAME") or "session"
    base_dir = resolved_env.parent if resolved_env else Path.cwd()
    if session_path is not None:
        session = _resolve_session_path(session_path, Path.cwd())
    else:
        session = _resolve_session_path(session_name, base_dir)

    settings_path = Path(user_config_dir(APP_NAME)) / "settings.json"
    log_dir = Path(user_log_dir(APP_NAME))

    return Config(
        api_id=api_id,
        api_hash=api_hash,
        session_path=session,
        env_path=resolved_env,
        settings=load_settings(settings_path),
        settings_path=settings_path,
        log_dir=log_dir,
        project_root=resolved_env.parent if resolved_env else None,
    )


def setup_logging(log_dir: Path) -> logging.Logger:
    """Configure file logging. Console output is left to Textual."""
    log_dir.mkdir(parents=True, exist_ok=True)
    logger = logging.getLogger("tgcli")
    logger.setLevel(logging.INFO)
    if not logger.handlers:
        handler = RotatingFileHandler(
            log_dir / "tgcli.log",
            maxBytes=1_000_000,
            backupCount=3,
            encoding="utf-8",
        )
        handler.setFormatter(
            logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
        )
        logger.addHandler(handler)

    telethon_logger = logging.getLogger("telethon")
    telethon_logger.setLevel(logging.WARNING)
    if not telethon_logger.handlers:
        telethon_logger.addHandler(logging.NullHandler())

    return logger
