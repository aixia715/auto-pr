import json
import urllib.error
import io
import pytest
import auto_pr.telegram_report as tg
from auto_pr.telegram_report import build_rich_message
from auto_pr.config import Config
from auto_pr.models import ResultRow


def test_build_rich_message_structure_and_content():
    rows = [
        ResultRow("reflow", 12, "Fix crash", "fixed", "done", "http://pr/1"),
        ResultRow("reflow", 7, "Vague", "skipped", "需明确:指哪个指标", None),
        ResultRow("speed", 3, "Bug", "failed", "测试未通过", None),
    ]
    stats = {"repos": 2, "issues": 3, "fixed": 1, "would_fix": 0,
             "skipped": 1, "failed": 1, "deferred": 0}
    payload = build_rich_message(stats, rows)
    # InputRichMessage: 必须且只能用 html(或 markdown)字段
    assert set(payload) == {"html"}
    html = payload["html"]

    assert "<h3>" in html and "auto-pr 每日汇总" in html
    assert "[DRY-RUN]" not in html

    assert "<p>" in html
    assert "扫描 2" in html
    assert "修复 1" in html
    assert "失败 1" in html

    # 表格 + 表头
    assert "<table" in html
    for h in ("仓库", "Issue", "状态", "备注"):
        assert f"<th>{h}</th>" in html
    # 行内容
    assert "<td>reflow</td>" in html
    assert "#12 Fix crash" in html
    assert "已修并提 PR" in html
    assert "<td>speed</td>" in html
    # PR 链接渲染成 <a href>
    assert '<a href="http://pr/1">http://pr/1</a>' in html
    # 无 PR 的行备注是纯文本
    assert "需明确:指哪个指标" in html


def test_build_rich_message_escapes_html():
    rows = [ResultRow("re<po", 1, "a & b <x>", "skipped", '说"明" <tag>', None)]
    stats = {"repos": 1, "issues": 1, "fixed": 0, "would_fix": 0,
             "skipped": 1, "failed": 0, "deferred": 0}
    html = build_rich_message(stats, rows)["html"]
    # 原始尖括号/&/引号必须被转义,不能注入标签
    assert "re&lt;po" in html
    assert "a &amp; b &lt;x&gt;" in html
    assert "<x>" not in html
    assert "<tag>" not in html


def test_build_rich_message_dry_run_marks_heading():
    stats = {"repos": 1, "issues": 1, "fixed": 0, "would_fix": 1,
             "skipped": 0, "failed": 0, "deferred": 0}
    rows = [ResultRow("reflow", 12, "Fix crash", "would_fix", "理由:clear", None)]
    html = build_rich_message(stats, rows, dry_run=True)["html"]
    assert "[DRY-RUN]" in html
    assert "将修复(dry-run) 1" in html
    assert "将会修复" in html


def _tg_config():
    return Config(
        smtp_host="", smtp_port=587, smtp_user="", smtp_password="",
        smtp_from="", to="", scan_root="/c", max_per_repo=3, max_total=9,
        fix_timeout_seconds=1800, telegram_bot_token="TOK", telegram_chat_id="999",
    )


_STATS = {"repos": 1, "issues": 1, "fixed": 1, "would_fix": 0,
          "skipped": 0, "failed": 0, "deferred": 0}
_ROWS = [ResultRow("reflow", 12, "t", "fixed", "done", "http://pr/1")]


def test_send_telegram_posts_to_api(monkeypatch):
    captured = {}

    def fake_post(url, payload_bytes, timeout=30):
        captured["url"] = url
        captured["body"] = json.loads(payload_bytes.decode())
        return {"ok": True, "result": {}}

    monkeypatch.setattr(tg, "_post", fake_post)
    tg.send_telegram(_tg_config(), _STATS, _ROWS)
    assert captured["url"] == "https://api.telegram.org/botTOK/sendRichMessage"
    assert captured["body"]["chat_id"] == "999"
    # 真实参数名是 rich_message,内容是 InputRichMessage({"html": ...})
    assert "rich_message" in captured["body"]
    assert "html" in captured["body"]["rich_message"]
    assert "<table" in captured["body"]["rich_message"]["html"]


def test_send_telegram_raises_on_not_ok(monkeypatch):
    def fake_post(url, payload_bytes, timeout=30):
        return {"ok": False, "description": "Bad Request: chat not found"}

    monkeypatch.setattr(tg, "_post", fake_post)
    with pytest.raises(RuntimeError, match="chat not found"):
        tg.send_telegram(_tg_config(), _STATS, _ROWS)


def test_post_surfaces_http_error_body(monkeypatch):
    """非 2xx 时应把 Telegram 返回 body 里的 description 带进异常,而非吞掉。"""
    body = b'{"ok":false,"error_code":400,"description":"Bad Request: rich message must be non-empty"}'
    err = urllib.error.HTTPError(
        url="u", code=400, msg="Bad Request", hdrs=None, fp=io.BytesIO(body))

    def fake_urlopen(req, timeout=30):
        raise err

    monkeypatch.setattr(tg.urllib.request, "urlopen", fake_urlopen)
    with pytest.raises(RuntimeError, match="rich message must be non-empty"):
        tg._post("http://x", b"{}")
