# Telegram 通知渠道 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 给 auto-pr 增加一个与邮件并列、独立开关的 Telegram 通知渠道,用 Bot API 10.1 的 `sendRichMessage` 把每日汇总渲染成富文本表格。

**Architecture:** 新增 `auto_pr/telegram_report.py`(纯函数 `build_rich_message` 构造富消息 payload + `send_telegram` 经 stdlib urllib 直打 Telegram HTTP API),与现有 `email_report.py` 对称。`config.py` 增加 `[telegram]` 配置与 `email_enabled`/`telegram_enabled` 派生属性,校验改为"至少一个渠道开启"。`orchestrator.run()` 末尾按渠道开关分发,每渠道独立 try/except。

**Tech Stack:** Python 3.12 stdlib(`urllib.request`、`json`、`dataclasses`)、pytest、Telegram Bot API 10.1 `sendRichMessage`。

**Spec:** `docs/superpowers/specs/2026-06-17-telegram-notify-design.md`

## 环境说明(执行者必读)
系统无 `pip`/`pytest`;虚拟环境在 `/home/tong/code/auto-pr/.venv`。所有测试用:
`/home/tong/code/auto-pr/.venv/bin/python -m pytest <args>`
当前分支:`feat/telegram-notify`(已从 master 切出)。运行期只依赖标准库。

## 新 API 的 schema(已核实)
`sendRichMessage` 是发布数日的新接口,起初确切 JSON schema 无法离线核实;实现期对照官网 + 真实发送已确认:
- 请求体:`{"chat_id": ..., "rich_message": InputRichMessage}`(富内容字段名是 **`rich_message`**,不是 `content`)。
- `InputRichMessage` **只接受 `html`(或 `markdown`)字符串**——富排版用富 HTML 标签表达(`<h1>`–`<h6>`/`<p>`/`<table bordered striped>`+`<th>/<td>`/`<a href>` 等),不是结构化 block 数组。命名实体仅支持少数几个,必须转义 `& < > "`。
所有富消息构造集中在 `build_rich_message`(返回 `{"html": ...}`)+ `send_telegram`(body 的 `rich_message` 字段)两处;单元测试锁定生成的 HTML,Task 5 用真实 bot 发一条做端到端验证。不要在别处散布该结构。

## File Structure
```
auto_pr/
├── config.py            # 改:+telegram 字段、+email_enabled/telegram_enabled、改校验
├── telegram_report.py   # 新:build_rich_message(纯) + send_telegram(urllib) + _post(传输层)
├── orchestrator.py       # 改:run() 末尾按渠道分发
└── email_report.py       # 不改
tests/
├── test_config.py        # 改:修旧用例 + 加 telegram 用例
├── test_telegram_report.py  # 新
└── test_orchestrator.py  # 改:旧用例补 enabled 属性 + 加多渠道用例
config.example.toml       # 改:+[telegram] 段
README.md                 # 改:+Telegram 配置与验证说明
```

---

## Task 1: config.py 支持 Telegram + 渠道开关

**Files:**
- Modify: `auto_pr/config.py`
- Modify: `tests/test_config.py`

- [ ] **Step 1: 改写测试 `tests/test_config.py`**(修旧用例 + 加新用例)。把整个文件替换为:

```python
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
    # 只填了邮件:email 开启、telegram 关闭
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
```

- [ ] **Step 2: 运行测试,确认失败**

Run: `/home/tong/code/auto-pr/.venv/bin/python -m pytest tests/test_config.py -q`
Expected: FAIL(`test_telegram_only_config_is_valid` 等因 `email_enabled`/`telegram_enabled`/telegram 字段不存在而报 AttributeError;`test_no_channel_configured_raises` 因旧消息不含"通知渠道"而 fail)。

- [ ] **Step 3: 修改 `auto_pr/config.py`**。把整个文件替换为:

```python
import os
import tomllib
from dataclasses import dataclass


@dataclass
class Config:
    smtp_host: str
    smtp_port: int
    smtp_user: str
    smtp_password: str
    smtp_from: str
    to: str
    scan_root: str
    max_per_repo: int
    max_total: int
    fix_timeout_seconds: int
    claude_model: str | None = None
    telegram_bot_token: str = ""
    telegram_chat_id: str = ""

    @property
    def email_enabled(self) -> bool:
        return all([self.smtp_host, self.smtp_user, self.smtp_password, self.to])

    @property
    def telegram_enabled(self) -> bool:
        return bool(self.telegram_bot_token and self.telegram_chat_id)


def load_config(path: str) -> Config:
    with open(path, "rb") as f:
        data = tomllib.load(f)

    smtp = data.get("smtp", {})
    run = data.get("run", {})
    telegram = data.get("telegram", {})

    cfg = Config(
        smtp_host=smtp.get("host", ""),
        smtp_port=int(smtp.get("port", 587)),
        smtp_user=smtp.get("user", ""),
        smtp_password=smtp.get("password", ""),
        smtp_from=smtp.get("from", "") or smtp.get("user", ""),
        to=smtp.get("to", ""),
        scan_root=os.path.expanduser(run.get("scan_root", "~/code")),
        max_per_repo=int(run.get("max_per_repo", 3)),
        max_total=int(run.get("max_total", 9)),
        fix_timeout_seconds=int(run.get("fix_timeout_seconds", 1800)),
        claude_model=run.get("claude_model") or None,
        telegram_bot_token=telegram.get("bot_token", ""),
        telegram_chat_id=telegram.get("chat_id", ""),
    )

    if not (cfg.email_enabled or cfg.telegram_enabled):
        raise ValueError("至少需要配置一个通知渠道(SMTP 或 Telegram)")
    return cfg
```

- [ ] **Step 4: 运行测试,确认通过**

Run: `/home/tong/code/auto-pr/.venv/bin/python -m pytest tests/test_config.py -q`
Expected: PASS(4 passed)。再跑全量 `... -m pytest -q` 确认无回归(注:此时 orchestrator 旧测试仍应通过,因为它们用的是 fake cfg 对象,尚未引用新属性——orchestrator 代码本任务未改)。

- [ ] **Step 5: Commit**

```bash
cd /home/tong/code/auto-pr
git add auto_pr/config.py tests/test_config.py
git commit -m "feat: add telegram config + per-channel enable flags"
```

---

## Task 2: build_rich_message(纯函数)

**Files:**
- Create: `auto_pr/telegram_report.py`
- Create: `tests/test_telegram_report.py`

- [ ] **Step 1: 写失败测试 `tests/test_telegram_report.py`**

```python
from auto_pr.telegram_report import build_rich_message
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
    # 行内容(按仓库名排序:reflow 在前,speed 在后)
    assert "<td>reflow</td>" in html
    assert "#12 Fix crash" in html
    assert "已修并提 PR" in html
    assert "<td>speed</td>" in html
    # 修复行备注渲染成 <a href>;无 PR 的行是纯文本
    assert '<a href="http://pr/1">http://pr/1</a>' in html
    assert "需明确:指哪个指标" in html


def test_build_rich_message_escapes_html():
    rows = [ResultRow("re<po", 1, "a & b <x>", "skipped", '说"明" <tag>', None)]
    stats = {"repos": 1, "issues": 1, "fixed": 0, "would_fix": 0,
             "skipped": 1, "failed": 0, "deferred": 0}
    html = build_rich_message(stats, rows)["html"]
    assert "re&lt;po" in html
    assert "a &amp; b &lt;x&gt;" in html
    assert "<x>" not in html and "<tag>" not in html


def test_build_rich_message_dry_run_marks_heading():
    stats = {"repos": 1, "issues": 1, "fixed": 0, "would_fix": 1,
             "skipped": 0, "failed": 0, "deferred": 0}
    rows = [ResultRow("reflow", 12, "Fix crash", "would_fix", "理由:clear", None)]
    html = build_rich_message(stats, rows, dry_run=True)["html"]
    assert "[DRY-RUN]" in html
    assert "将修复(dry-run) 1" in html
    assert "将会修复" in html  # would_fix 状态文案
```

- [ ] **Step 2: 运行测试,确认失败**

Run: `/home/tong/code/auto-pr/.venv/bin/python -m pytest tests/test_telegram_report.py -q`
Expected: FAIL(ModuleNotFoundError: No module named 'auto_pr.telegram_report')。

- [ ] **Step 3: 实现 `auto_pr/telegram_report.py`**(本任务只写到 build_rich_message;send_telegram 在 Task 3 追加)

```python
import datetime
import html
import json
import urllib.request
import urllib.error
from collections import defaultdict
from auto_pr.config import Config
from auto_pr.models import ResultRow

# Telegram 端状态文案(与邮件渠道含义一致,各渠道各持一份以保持模块独立)
_STATUS_LABEL = {
    "fixed": "✅ 已修并提 PR",
    "would_fix": "🔍 将会修复(dry-run,未实际改动)",
    "skipped": "⏭️ 跳过",
    "failed": "❌ 修复失败",
    "deferred": "⏸️ 本次未处理",
}


def _esc(text: str) -> str:
    """转义为 Telegram 富 HTML 安全文本(& < > " '),避免内容被当成标签。"""
    return html.escape(text or "", quote=True)


def build_rich_message(stats: dict, rows: list[ResultRow], dry_run: bool = False) -> dict:
    """构造 sendRichMessage 的 InputRichMessage(Bot API 10.1)。

    InputRichMessage 只接受 `html`(或 `markdown`)字符串字段;富排版(标题/段落/
    表格/链接)用受支持的富 HTML 标签表达。所有富消息结构都集中在本函数,
    schema 变动只需改这里与 send_telegram 的 body 字段名。"""
    prefix = "[DRY-RUN] " if dry_run else ""
    title = f"{prefix}auto-pr 每日汇总 · {datetime.date.today().isoformat()}"

    would = stats.get("would_fix", 0)
    would_part = f"将修复(dry-run) {would} · " if would else ""
    overview = (
        f"扫描 {stats.get('repos', 0)} 个仓库 · 共 {stats.get('issues', 0)} issue · "
        f"修复 {stats.get('fixed', 0)} · {would_part}"
        f"跳过 {stats.get('skipped', 0)} · 失败 {stats.get('failed', 0)} · "
        f"未处理 {stats.get('deferred', 0)}"
    )

    by_repo = defaultdict(list)
    for r in rows:
        by_repo[r.repo].append(r)

    header = "".join(f"<th>{h}</th>" for h in ("仓库", "Issue", "状态", "备注"))
    body_rows = []
    for repo in sorted(by_repo):
        for r in by_repo[repo]:
            label = _STATUS_LABEL.get(r.status, r.status)
            if r.pr_url:
                note = f'<a href="{_esc(r.pr_url)}">{_esc(r.pr_url)}</a>'
            else:
                note = _esc(r.note or "")
            cells = (
                f"<td>{_esc(r.repo)}</td>"
                f"<td>#{r.number} {_esc(r.title)}</td>"
                f"<td>{_esc(label)}</td>"
                f"<td>{note}</td>"
            )
            body_rows.append(f"<tr>{cells}</tr>")

    table = f"<table bordered striped><tr>{header}</tr>{''.join(body_rows)}</table>"
    html_content = f"<h3>{_esc(title)}</h3><p>{_esc(overview)}</p>{table}"
    return {"html": html_content}
```

- [ ] **Step 4: 运行测试,确认通过**

Run: `/home/tong/code/auto-pr/.venv/bin/python -m pytest tests/test_telegram_report.py -q`
Expected: PASS(3 passed)。再跑全量确认无回归。

- [ ] **Step 5: Commit**

```bash
cd /home/tong/code/auto-pr
git add auto_pr/telegram_report.py tests/test_telegram_report.py
git commit -m "feat: add build_rich_message for telegram summary table"
```

---

## Task 3: send_telegram(经 urllib 打 API)

**Files:**
- Modify: `auto_pr/telegram_report.py`(追加 `_post` 与 `send_telegram`)
- Modify: `tests/test_telegram_report.py`(追加发送测试)

- [ ] **Step 1: 追加失败测试到 `tests/test_telegram_report.py`** 顶部补充 import,文件末尾追加测试:

在文件最上方的 import 区改为:
```python
import json
import io
import urllib.error
import pytest
import auto_pr.telegram_report as tg
from auto_pr.telegram_report import build_rich_message
from auto_pr.config import Config
from auto_pr.models import ResultRow
```

文件末尾追加:
```python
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
```

- [ ] **Step 2: 运行测试,确认失败**

Run: `/home/tong/code/auto-pr/.venv/bin/python -m pytest tests/test_telegram_report.py -q`
Expected: FAIL(`AttributeError: module ... has no attribute '_post'` / `send_telegram`)。

- [ ] **Step 3: 在 `auto_pr/telegram_report.py` 末尾追加** `_post` 与 `send_telegram`(模块顶部 import 已含 `json`、`urllib.request`、`urllib.error`、`Config`):

```python
_API_URL = "https://api.telegram.org/bot{token}/sendRichMessage"


def _post(url: str, payload_bytes: bytes, timeout: int = 30) -> dict:
    req = urllib.request.Request(
        url, data=payload_bytes,
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode())
    except urllib.error.HTTPError as e:
        # Telegram 把真正的失败原因放在响应 body 的 description 里;不读就只剩
        # "HTTP Error 400: Bad Request",排查无从下手。
        detail = e.read().decode(errors="replace")
        try:
            desc = json.loads(detail).get("description") or detail
        except json.JSONDecodeError:
            desc = detail
        raise RuntimeError(f"Telegram HTTP {e.code}: {desc}") from e


def send_telegram(config: Config, stats: dict, rows: list[ResultRow],
                  dry_run: bool = False) -> None:
    rich_message = build_rich_message(stats, rows, dry_run)
    body = {"chat_id": config.telegram_chat_id, "rich_message": rich_message}
    url = _API_URL.format(token=config.telegram_bot_token)
    result = _post(url, json.dumps(body).encode("utf-8"))
    if not result.get("ok"):
        raise RuntimeError(f"Telegram 发送失败: {result.get('description')}")
```

- [ ] **Step 4: 运行测试,确认通过**

Run: `/home/tong/code/auto-pr/.venv/bin/python -m pytest tests/test_telegram_report.py -q`
Expected: PASS(4 passed)。再跑全量确认无回归。

- [ ] **Step 5: Commit**

```bash
cd /home/tong/code/auto-pr
git add auto_pr/telegram_report.py tests/test_telegram_report.py
git commit -m "feat: add send_telegram via urllib"
```

---

## Task 4: orchestrator 按渠道分发

**Files:**
- Modify: `auto_pr/orchestrator.py`
- Modify: `tests/test_orchestrator.py`

- [ ] **Step 1: 改 `tests/test_orchestrator.py`**——给两个既有测试的 fake cfg 补 `email_enabled`/`telegram_enabled`,并追加多渠道测试。

(a) 第一个测试 `test_run_end_to_end_with_stubs`:把
```python
    cfg.smtp_host = "h"; cfg.to = "t"
    monkeypatch.setattr(orch, "load_config", lambda p: cfg)
```
改为
```python
    cfg.smtp_host = "h"; cfg.to = "t"
    cfg.email_enabled = True; cfg.telegram_enabled = False
    monkeypatch.setattr(orch, "load_config", lambda p: cfg)
```

(b) 第二个测试 `test_run_dry_run_does_not_fix`:把
```python
    cfg.smtp_host = "h"; cfg.to = "t"
    monkeypatch.setattr(orch, "load_config", lambda p: cfg)
```
改为
```python
    cfg.smtp_host = "h"; cfg.to = "t"
    cfg.email_enabled = True; cfg.telegram_enabled = False
    monkeypatch.setattr(orch, "load_config", lambda p: cfg)
```

(c) 文件末尾追加两个测试:
```python
def _base_cfg():
    cfg = type("C", (), {})()
    cfg.scan_root = "/code"; cfg.max_per_repo = 3; cfg.max_total = 9
    cfg.fix_timeout_seconds = 60; cfg.claude_model = None
    cfg.smtp_host = "h"; cfg.to = "t"
    return cfg


def _stub_pipeline(monkeypatch, cfg):
    monkeypatch.setattr(orch, "load_config", lambda p: cfg)
    repo = Repo("reflow", "/code/reflow", "o/reflow", "main")
    monkeypatch.setattr(orch, "discover_repos", lambda root: [repo])
    monkeypatch.setattr(orch.github, "list_open_issues",
                        lambda r: [Issue(12, "Fix crash", "trace", [])])
    monkeypatch.setattr(orch.github, "find_open_pr_for_issue", lambda r, n: None)
    cls = Classification(fixable=[FixableItem(12, 1, None, "clear")], skipped=[])
    monkeypatch.setattr(orch, "classify", lambda repo, iss, model=None: cls)
    monkeypatch.setattr(orch, "fix_issue",
                        lambda repo, item, work_root, branch_of, timeout, issue=None:
                        ResultRow(repo.name, item.number, issue.title if issue else "",
                                  "fixed", "done", "http://pr/1"))


def test_run_sends_both_channels_when_enabled(monkeypatch, tmp_path):
    cfg = _base_cfg()
    cfg.email_enabled = True; cfg.telegram_enabled = True
    _stub_pipeline(monkeypatch, cfg)
    calls = {"email": 0, "telegram": 0}
    monkeypatch.setattr(orch, "send_email",
                        lambda config, subject, html: calls.__setitem__("email", calls["email"] + 1))
    monkeypatch.setattr(orch, "send_telegram",
                        lambda config, stats, rows, dry_run=False: calls.__setitem__("telegram", calls["telegram"] + 1))
    orch.run("dummy", work_root=str(tmp_path), log_dir=str(tmp_path))
    assert calls == {"email": 1, "telegram": 1}


def test_run_telegram_only_and_failure_isolated(monkeypatch, tmp_path):
    cfg = _base_cfg()
    cfg.email_enabled = False; cfg.telegram_enabled = True
    _stub_pipeline(monkeypatch, cfg)
    calls = {"email": 0, "telegram": 0}

    def boom_email(config, subject, html):
        calls["email"] += 1
    def boom_telegram(config, stats, rows, dry_run=False):
        calls["telegram"] += 1
        raise RuntimeError("telegram down")

    monkeypatch.setattr(orch, "send_email", boom_email)
    monkeypatch.setattr(orch, "send_telegram", boom_telegram)
    # 不应抛异常:telegram 失败被捕获;email 未启用故不调用
    orch.run("dummy", work_root=str(tmp_path), log_dir=str(tmp_path))
    assert calls["email"] == 0
    assert calls["telegram"] == 1
```

- [ ] **Step 2: 运行测试,确认失败**

Run: `/home/tong/code/auto-pr/.venv/bin/python -m pytest tests/test_orchestrator.py -q`
Expected: FAIL(新测试因 `orch.send_telegram` 不存在 / orchestrator 仍无条件 send_email 而 telegram-only 用例不符;旧测试因 cfg 现已带 enabled 属性但 orchestrator 未引用,行为暂未变——重点是新两条 fail)。

- [ ] **Step 3: 改 `auto_pr/orchestrator.py`**

(a) 在 import 区,把
```python
from auto_pr.email_report import build_html, send_email
```
之后加一行:
```python
from auto_pr.telegram_report import send_telegram
```

(b) 把 `run()` 末尾这段:
```python
    html = build_html(stats, rows)
    prefix = "[auto-pr][DRY-RUN] " if dry_run else "[auto-pr] "
    action = f"将修复 {stats['would_fix']}" if dry_run else f"修复 {stats['fixed']}"
    subject = (f"{prefix}{datetime.date.today().isoformat()} "
               f"{action} / 跳过 {stats['skipped']} / 失败 {stats['failed']}")
    send_email(cfg, subject, html)
    _log(log_dir, f"完成: {stats}")
```
替换为:
```python
    prefix = "[auto-pr][DRY-RUN] " if dry_run else "[auto-pr] "
    action = f"将修复 {stats['would_fix']}" if dry_run else f"修复 {stats['fixed']}"
    subject = (f"{prefix}{datetime.date.today().isoformat()} "
               f"{action} / 跳过 {stats['skipped']} / 失败 {stats['failed']}")

    if cfg.email_enabled:
        try:
            send_email(cfg, subject, build_html(stats, rows))
        except Exception as e:  # noqa: BLE001 — 单渠道失败不应中断整体
            _log(log_dir, f"邮件发送失败: {e}")
    if cfg.telegram_enabled:
        try:
            send_telegram(cfg, stats, rows, dry_run=dry_run)
        except Exception as e:  # noqa: BLE001
            _log(log_dir, f"Telegram 发送失败: {e}")
    _log(log_dir, f"完成: {stats}")
```

- [ ] **Step 4: 运行测试,确认通过**

Run: `/home/tong/code/auto-pr/.venv/bin/python -m pytest tests/test_orchestrator.py -q`
Expected: PASS(4 passed)。再跑全量 `... -m pytest -q` 确认全绿。

- [ ] **Step 5: Commit**

```bash
cd /home/tong/code/auto-pr
git add auto_pr/orchestrator.py tests/test_orchestrator.py
git commit -m "feat: dispatch summary to email and/or telegram per channel"
```

---

## Task 5: 配置模板、README 与真实验证

**Files:**
- Modify: `config.example.toml`
- Modify: `README.md`

- [ ] **Step 1: 在 `config.example.toml` 末尾(`[run]` 段之前或之后均可,放 `[smtp]` 之后)追加** `[telegram]` 段。具体:在 `[smtp]` 段的最后一行 `to = ""` 之后、`[run]` 之前插入:

```toml

[telegram]
bot_token = ""     # @BotFather 申请的 bot token,留空则不发 Telegram
chat_id = ""       # 接收通知的 chat id(个人或群),留空则不发 Telegram
```

并把文件顶部注释由(若存在)"填写 SMTP" 调整为说明"SMTP 与 Telegram 至少配置一个"。具体把现有首行注释块替换为:
```toml
# 复制为 config.toml 并填写;config.toml 已被 .gitignore 忽略。
# chmod 600 config.toml 以保护密钥。
# 通知渠道:SMTP 与 Telegram 至少配置一个(两个都填则都发)。
```

- [ ] **Step 2: 在 `README.md` 的"配置"小节追加 Telegram 说明。** 在 `## 配置` 小节末尾追加:

```markdown

### Telegram 通知(可选,与邮件并列)
1. 找 [@BotFather](https://t.me/BotFather) 发 `/newbot` 创建 bot,拿到 `bot_token`。
2. 给 bot 发一条消息,然后访问 `https://api.telegram.org/bot<token>/getUpdates` 取 `chat.id` 作为 `chat_id`(群聊把 bot 拉进群后同理)。
3. 在 `config.toml` 的 `[telegram]` 填 `bot_token` 与 `chat_id`。
4. SMTP 与 Telegram 至少填一个;两个都填则两个渠道都发,互不影响。

> Telegram 用 Bot API 10.1 的 `sendRichMessage`(富文本表格)。这是较新的接口,首次启用请先用 `--dry-run` 跑一次确认渲染正常(见下)。
```

- [ ] **Step 3: 全量测试**

Run: `/home/tong/code/auto-pr/.venv/bin/python -m pytest -q`
Expected: 全部 PASS。

- [ ] **Step 4: Commit**

```bash
cd /home/tong/code/auto-pr
git add config.example.toml README.md
git commit -m "docs: document telegram config and dry-run verification"
```

- [ ] **Step 5: 真实验证(需用户提供 bot_token + chat_id,手动)**

> 由用户在 `config.toml` 填好 `[telegram]` 后手动执行:
> ```bash
> cd ~/code/auto-pr && python3 run.py --dry-run
> ```
> 验证:Telegram 收到一条富文本消息,标题带 `[DRY-RUN]`,表格列为 `仓库/Issue/状态/备注`,修复行的备注是可点的 PR 链接。
> **实现期已核实并修正**:首次发送报 `400 rich message must be non-empty`,排查确认真实 schema 是 `rich_message: {"html": ...}`(非 `content.blocks`),已据此改正 `build_rich_message`/`send_telegram`/`_post` 三处并真实发送验证 `ok=true`。若日后 API 再变,仍只需调这两处函数。

---

## Self-Review

**Spec coverage:**
- 两渠道独立、按配置开关 → Task 1(`email_enabled`/`telegram_enabled`)+ Task 4(分发)✅
- `sendRichMessage` 富文本表格、只用基本标签 → Task 2(富 HTML `<h3>`/`<p>`/`<table>`)✅
- stdlib urllib、不引第三方库 → Task 3 ✅
- 不做 HTML 回退 → Task 3/4(失败仅抛错+日志)✅
- config `[telegram]` 段 + 校验改"至少一个渠道" → Task 1 + Task 5(模板)✅
- orchestrator 渠道级 try/except 隔离 → Task 4 ✅
- dry-run 反映到 TG(标题/总览/状态)→ Task 2 + Task 4 传 `dry_run` ✅
- 富消息结构隔离在 build_rich_message(返回 `{"html": ...}`)+ 实现期真实验证已确认 schema → Task 2 注释 + Task 5 Step 5 ✅
- 测试:build_rich_message / send_telegram / config / orchestrator → Task 2/3/1/4 ✅
- README + 模板 → Task 5 ✅

**Placeholder scan:** 无 TODO/TBD;每个代码步骤含完整代码;Task 5 Step 5 的真实发送验证已执行并据实修正 schema(限定到 `build_rich_message`/`send_telegram`/`_post`),非占位。

**Type consistency:** `send_telegram(config, stats, rows, dry_run=False)`、`build_rich_message(stats, rows, dry_run=False)`、`_post(url, payload_bytes, timeout=30)`、`Config(... telegram_bot_token, telegram_chat_id)`、`email_enabled`/`telegram_enabled` 属性,在各 Task 与测试中一致。orchestrator 导入 `send_telegram`,测试 monkeypatch `orch.send_telegram`/`orch.send_email` 一致。富消息载体 `build_rich_message` 返回 `{"html": <富 HTML>}`、`send_telegram` 放进 body 的 `rich_message` 字段,在 Task 2 定义、Task 3 测试断言一致。
