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
    # scan_root 应展开 ~
    assert not cfg.scan_root.startswith("~")


def test_missing_required_smtp_field_raises(tmp_path):
    path = _write(tmp_path, """
        [smtp]
        host = ""
        port = 587
        user = ""
        password = ""
        from = ""
        to = ""

        [run]
        scan_root = "~/code"
        max_per_repo = 3
        max_total = 9
        fix_timeout_seconds = 1800
    """)
    with pytest.raises(ValueError, match="smtp"):
        load_config(path)
