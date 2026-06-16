import auto_pr.email_report as er
from auto_pr.email_report import build_html, send_email
from auto_pr.models import ResultRow
from auto_pr.config import Config


def test_build_html_contains_rows_and_stats():
    rows = [
        ResultRow("reflow", 12, "Fix crash", "fixed", "done", "http://pr/1"),
        ResultRow("reflow", 7, "Vague", "skipped", "需明确:指哪个指标", None),
        ResultRow("speed", 3, "Bug", "failed", "测试未通过", None),
    ]
    stats = {"repos": 2, "issues": 3, "fixed": 1, "skipped": 1, "failed": 1, "deferred": 0}
    html = build_html(stats, rows)
    assert "Fix crash" in html
    assert "http://pr/1" in html
    assert "需明确:指哪个指标" in html
    assert "reflow" in html and "speed" in html
    # 总览数字
    assert ">1<" in html or "修复" in html


def test_send_email_uses_smtp(monkeypatch):
    cfg = Config(smtp_host="smtp.x", smtp_port=587, smtp_user="me",
                 smtp_password="pw", smtp_from="me@x", to="boss@x",
                 scan_root="/c", max_per_repo=3, max_total=9, fix_timeout_seconds=1800)
    sent = {}

    class FakeSMTP:
        def __init__(self, host, port, timeout=None):
            sent["addr"] = (host, port)
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def starttls(self): sent["tls"] = True
        def login(self, u, p): sent["login"] = (u, p)
        def send_message(self, msg): sent["msg"] = msg

    monkeypatch.setattr(er.smtplib, "SMTP", FakeSMTP)
    send_email(cfg, "subject here", "<b>hi</b>")
    assert sent["addr"] == ("smtp.x", 587)
    assert sent["tls"] is True
    assert sent["login"] == ("me", "pw")
    assert sent["msg"]["Subject"] == "subject here"
    assert sent["msg"]["To"] == "boss@x"
