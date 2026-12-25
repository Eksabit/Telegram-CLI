from __future__ import annotations

import json
from pathlib import Path

import pytest

import tgcli.config as config_module
from tgcli.config import load_config


def test_load_config_from_env_file(tmp_path: Path, monkeypatch) -> None:
    env_path = tmp_path / ".env"
    env_path.write_text(
        "API_ID=12345\nAPI_HASH=abcdef\nSESSION_NAME=mysession\n",
        encoding="utf-8",
    )
    for key in ("API_ID", "API_HASH", "SESSION_NAME"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setattr(
        config_module, "user_config_dir", lambda app_name: str(tmp_path / "config")
    )
    monkeypatch.setattr(
        config_module, "user_log_dir", lambda app_name: str(tmp_path / "logs")
    )

    config = load_config(env_path)

    assert config.api_id == 12345
    assert config.api_hash == "abcdef"
    assert config.session_path == tmp_path / "mysession.session"
    assert config.project_root == tmp_path
    assert config.settings.language == "ru"


def test_explicit_session_path_overrides_env(tmp_path: Path, monkeypatch) -> None:
    env_path = tmp_path / ".env"
    env_path.write_text(
        "API_ID=1\nAPI_HASH=x\nSESSION_NAME=from_env\n", encoding="utf-8"
    )
    for key in ("API_ID", "API_HASH", "SESSION_NAME"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setattr(
        config_module, "user_config_dir", lambda app_name: str(tmp_path / "config")
    )
    monkeypatch.setattr(
        config_module, "user_log_dir", lambda app_name: str(tmp_path / "logs")
    )

    config = load_config(env_path, session_path=tmp_path / "accounts" / "work")

    assert config.session_path == tmp_path / "accounts" / "work.session"


def test_explicit_session_path_relative_to_cwd(tmp_path: Path, monkeypatch) -> None:
    env_path = tmp_path / ".env"
    env_path.write_text("API_ID=1\nAPI_HASH=x\n", encoding="utf-8")
    for key in ("API_ID", "API_HASH", "SESSION_NAME"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setattr(
        config_module, "user_config_dir", lambda app_name: str(tmp_path / "config")
    )
    monkeypatch.setattr(
        config_module, "user_log_dir", lambda app_name: str(tmp_path / "logs")
    )
    monkeypatch.chdir(tmp_path)

    config = load_config(env_path, session_path="accounts/extra.session")

    assert config.session_path.resolve() == (tmp_path / "accounts" / "extra.session").resolve()


def test_explicit_session_path_expands_home(tmp_path: Path, monkeypatch) -> None:
    env_path = tmp_path / ".env"
    env_path.write_text("API_ID=1\nAPI_HASH=x\n", encoding="utf-8")
    for key in ("API_ID", "API_HASH", "SESSION_NAME"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setattr(
        config_module, "user_config_dir", lambda app_name: str(tmp_path / "config")
    )
    monkeypatch.setattr(
        config_module, "user_log_dir", lambda app_name: str(tmp_path / "logs")
    )
    monkeypatch.setenv("HOME", str(tmp_path))

    config = load_config(env_path, session_path="~/tgcli/acc")

    assert config.session_path == tmp_path / "tgcli" / "acc.session"


def test_settings_roundtrip(tmp_path: Path, monkeypatch) -> None:
    env_path = tmp_path / ".env"
    env_path.write_text("API_ID=1\nAPI_HASH=x\n", encoding="utf-8")
    for key in ("API_ID", "API_HASH", "SESSION_NAME"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setattr(
        config_module, "user_config_dir", lambda app_name: str(tmp_path / "config")
    )
    monkeypatch.setattr(
        config_module, "user_log_dir", lambda app_name: str(tmp_path / "logs")
    )

    config = load_config(env_path)
    config.settings.last_chat_id = 42
    config.save_settings()

    reloaded = load_config(env_path)
    assert reloaded.settings.last_chat_id == 42


def test_old_default_theme_is_migrated(tmp_path: Path) -> None:
    settings_path = tmp_path / "settings.json"
    settings_path.write_text(
        '{"language": "ru", "theme": "textual-dark"}', encoding="utf-8"
    )

    settings = config_module.load_settings(settings_path)

    assert settings.theme == config_module.DEFAULT_THEME
    assert settings.version == config_module.SETTINGS_VERSION

    migrated = json.loads(settings_path.read_text(encoding="utf-8"))
    assert migrated["theme"] == config_module.DEFAULT_THEME
    assert migrated["version"] == config_module.SETTINGS_VERSION


def test_explicit_theme_is_kept_after_migration(tmp_path: Path) -> None:
    settings_path = tmp_path / "settings.json"
    settings_path.write_text(
        '{"version": 1, "theme": "textual-dark"}', encoding="utf-8"
    )

    settings = config_module.load_settings(settings_path)

    assert settings.theme == "textual-dark"


def test_atomic_settings_save_leaves_no_temp_files(tmp_path: Path) -> None:
    settings_path = tmp_path / "config" / "settings.json"
    settings = config_module.Settings(last_chat_id=7)
    config = config_module.Config(
        api_id=1,
        api_hash="x",
        session_path=tmp_path / "session.session",
        env_path=tmp_path / ".env",
        settings=settings,
        settings_path=settings_path,
        log_dir=tmp_path / "logs",
        project_root=tmp_path,
    )

    config.save_settings()

    assert settings_path.is_file()
    assert list(settings_path.parent.glob(".*.tmp")) == []
    assert config_module.load_settings(settings_path).last_chat_id == 7


def test_corrupt_settings_are_not_destroyed(tmp_path: Path) -> None:
    settings_path = tmp_path / "settings.json"
    settings_path.write_text("{broken json", encoding="utf-8")

    settings = config_module.load_settings(settings_path)

    assert settings == config_module.Settings()
    assert settings_path.read_text(encoding="utf-8") == "{broken json"


def test_invalid_settings_types_fall_back_to_defaults(tmp_path: Path) -> None:
    settings_path = tmp_path / "settings.json"
    settings_path.write_text(
        '{"version": "bad", "language": 123, "theme": null, '
        '"last_chat_id": "abc", "download_dir": 5}',
        encoding="utf-8",
    )

    settings = config_module.load_settings(settings_path)

    assert settings == config_module.Settings()


def test_negative_api_id_is_rejected(tmp_path: Path, monkeypatch) -> None:
    env_path = tmp_path / ".env"
    env_path.write_text("API_ID=-5\nAPI_HASH=x\n", encoding="utf-8")
    for key in ("API_ID", "API_HASH", "SESSION_NAME"):
        monkeypatch.delenv(key, raising=False)

    with pytest.raises(config_module.ConfigError, match="положительным"):
        config_module.load_config(env_path)

