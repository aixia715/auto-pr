import textwrap
import pytest
from auto_pr.config import load_config, Config


def _write(tmp_path, content):
    p = tmp_path / "config.toml"
    p.write_text(textwrap.dedent(content))
    return str(p)


def test_load_valid_config(tmp_path):
    path = _write(tmp_path, """
        [smtp]
        host = "smtp.gmail.com"
        port = 587
        user = "me@gmail.com"
        password = "app-pw"
        from = "me@gmail.com"
        to = "boss@example.com"

        [run]
        scan_root = "~/code"
        max_per_repo = 3
        max_total = 9
        fix_timeout_seconds = 1800
    """)
    cfg = load_config(path)
    assert isinstance(cfg, Config)
    assert cfg.smtp_host == "smtp.gmail.com"
    assert cfg.smtp_port == 587
    assert cfg.to == "boss@example.com"
    assert cfg.max_per_repo == 3
    assert cfg.max_total == 9
    assert not cfg.scan_root.startswith("~")
    assert cfg.email_enabled is True
    assert cfg.telegram_enabled is False


def test_telegram_only_config_is_valid(tmp_path):
    path = _write(tmp_path, """
        [telegram]
        bot_token = "123:ABC"
        chat_id = "999"

        [run]
        scan_root = "~/code"
        max_per_repo = 3
        max_total = 9
        fix_timeout_seconds = 1800
    """)
    cfg = load_config(path)
    assert cfg.telegram_enabled is True
    assert cfg.email_enabled is False
    assert cfg.telegram_bot_token == "123:ABC"
    assert cfg.telegram_chat_id == "999"


def test_both_channels_config(tmp_path):
    path = _write(tmp_path, """
        [smtp]
        host = "smtp.gmail.com"
        port = 587
        user = "me@gmail.com"
        password = "app-pw"
        to = "boss@example.com"

        [telegram]
        bot_token = "123:ABC"
        chat_id = "999"

        [run]
        scan_root = "~/code"
        max_per_repo = 3
        max_total = 9
        fix_timeout_seconds = 1800
    """)
    cfg = load_config(path)
    assert cfg.email_enabled is True
    assert cfg.telegram_enabled is True


def test_no_channel_configured_raises(tmp_path):
    path = _write(tmp_path, """
        [smtp]
        host = ""
        port = 587
        user = ""
        password = ""
        to = ""

        [run]
        scan_root = "~/code"
        max_per_repo = 3
        max_total = 9
        fix_timeout_seconds = 1800
    """)
    with pytest.raises(ValueError, match="通知渠道"):
        load_config(path)
