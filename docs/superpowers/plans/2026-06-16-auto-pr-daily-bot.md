# auto-pr 每日自动修复机器人 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 构建一个每天 16:00 由 cron 触发的 Python 程序,遍历 `~/code` 下的 GitHub 仓库,用 Claude 挑选清晰可做的 issue 自动修复、测试并开正式 PR,最后发邮件汇总。

**Architecture:** 一个 `auto_pr` Python 包,按职责拆分为多个聚焦的小模块(配置、仓库发现、gh 封装、分类、名额规划、修复、邮件、编排)。所有外部命令(`gh`/`claude`/`git`)经一个统一的 `shell.run` 封装调用,测试时 monkeypatch 它即可隔离副作用。代码改动只在 `~/code/auto-pr/work/` 的隔离 git worktree 中进行,绝不触碰用户的原始工作目录。

**Tech Stack:** Python 3.12(stdlib:`tomllib`、`smtplib`、`subprocess`、`dataclasses`)、pytest、`gh` CLI、`claude` CLI、git worktree。邮件用 stdlib `smtplib`(替代 msmtp,免安装,SMTP+app password 模型不变)。

**Spec:** `docs/superpowers/specs/2026-06-16-auto-pr-daily-bot-design.md`

---

## File Structure

```
auto-pr/
├── run.py                     # 入口:调用 orchestrator.run()
├── cron_wrapper.sh            # cron 薄壳:设置 PATH 后调 run.py,日志重定向
├── config.example.toml        # 配置模板(真实 config.toml 被 gitignore)
├── requirements.txt           # pytest(运行期仅用 stdlib)
├── auto_pr/
│   ├── __init__.py
│   ├── models.py              # dataclass:Repo/Issue/FixableItem/SkippedItem/Classification/PlannedItem/ResultRow
│   ├── shell.py               # run():subprocess 统一封装(可被 mock)
│   ├── config.py              # load_config():读取并校验 config.toml
│   ├── repos.py               # discover_repos()/parse_github_remote()
│   ├── github.py              # gh CLI 封装:列 issue/标签/查 PR/建 PR
│   ├── classify.py            # build_prompt()/parse_classification()/classify()
│   ├── planning.py            # allocate():轮转名额分配
│   ├── fix.py                 # fix_issue():worktree 生命周期 + Claude 修复 + git/PR
│   ├── email_report.py        # build_html()/send_email()
│   └── orchestrator.py        # run():串起全流程 + 日志
└── tests/
    ├── __init__.py
    ├── test_config.py
    ├── test_repos.py
    ├── test_github.py
    ├── test_classify.py
    ├── test_planning.py
    ├── test_fix.py
    └── test_email_report.py
```

每个模块单一职责;shell 化的模块(repos/github/classify/fix)依赖 `shell.run`,测试时统一 monkeypatch;纯逻辑(models/config/planning/email_report/classify 的解析)直接单测。

---

## Task 0: 项目脚手架与 pytest

**Files:**
- Create: `requirements.txt`, `auto_pr/__init__.py`, `tests/__init__.py`, `pytest.ini`

- [ ] **Step 1: 安装 pytest**

Run: `pip install pytest`
Expected: 安装成功(`pytest --version` 可用)。

- [ ] **Step 2: 创建包与测试目录骨架**

`requirements.txt`:
```
pytest
```

`auto_pr/__init__.py`:
```python
```
(空文件)

`tests/__init__.py`:
```python
```
(空文件)

`pytest.ini`:
```ini
[pytest]
testpaths = tests
```

- [ ] **Step 3: 验证 pytest 能收集到 0 个测试**

Run: `cd /home/tong/code/auto-pr && python -m pytest -q`
Expected: `no tests ran`(退出码 5,正常)。

- [ ] **Step 4: Commit**

```bash
cd /home/tong/code/auto-pr
git add requirements.txt auto_pr/__init__.py tests/__init__.py pytest.ini
git commit -m "chore: scaffold auto_pr package and pytest"
```

---

## Task 1: 数据模型 models.py

**Files:**
- Create: `auto_pr/models.py`
- Test: `tests/test_models.py`(轻量,验证构造)

- [ ] **Step 1: 写失败测试**

`tests/test_models.py`:
```python
from auto_pr.models import (
    Repo, Issue, FixableItem, SkippedItem, Classification, PlannedItem, ResultRow,
)


def test_models_construct():
    repo = Repo(name="reflow", path="/home/tong/code/reflow",
                owner_repo="aixia715/reflow", default_branch="main")
    issue = Issue(number=12, title="t", body="b", labels=["bug"])
    fx = FixableItem(number=12, order=1, depends_on=None, reason="clear")
    sk = SkippedItem(number=7, reason="vague", needs_clarification="what API?")
    cls = Classification(fixable=[fx], skipped=[sk])
    planned = PlannedItem(repo=repo, item=fx)
    row = ResultRow(repo="reflow", number=12, title="t",
                    status="fixed", note="", pr_url="http://x")
    assert repo.owner_repo == "aixia715/reflow"
    assert issue.number == 12
    assert cls.fixable[0].order == 1
    assert planned.item.depends_on is None
    assert row.status == "fixed"
```

- [ ] **Step 2: 运行,确认失败**

Run: `python -m pytest tests/test_models.py -q`
Expected: FAIL — `ModuleNotFoundError: No module named 'auto_pr.models'`。

- [ ] **Step 3: 实现 models.py**

`auto_pr/models.py`:
```python
from dataclasses import dataclass, field


@dataclass
class Repo:
    name: str
    path: str
    owner_repo: str          # "owner/repo"
    default_branch: str


@dataclass
class Issue:
    number: int
    title: str
    body: str
    labels: list[str] = field(default_factory=list)


@dataclass
class FixableItem:
    number: int
    order: int               # 仓库内技术执行顺序(1 起)
    depends_on: int | None   # 依赖的同仓库 issue 编号,无则 None
    reason: str


@dataclass
class SkippedItem:
    number: int
    reason: str
    needs_clarification: str


@dataclass
class Classification:
    fixable: list[FixableItem]
    skipped: list[SkippedItem]


@dataclass
class PlannedItem:
    repo: Repo
    item: FixableItem


@dataclass
class ResultRow:
    repo: str
    number: int
    title: str
    status: str              # "fixed" | "skipped" | "failed" | "deferred"
    note: str
    pr_url: str | None = None
```

- [ ] **Step 4: 运行,确认通过**

Run: `python -m pytest tests/test_models.py -q`
Expected: PASS(1 passed)。

- [ ] **Step 5: Commit**

```bash
git add auto_pr/models.py tests/test_models.py
git commit -m "feat: add data models"
```

---

## Task 2: shell.run 封装

**Files:**
- Create: `auto_pr/shell.py`
- Test: `tests/test_shell.py`

- [ ] **Step 1: 写失败测试**

`tests/test_shell.py`:
```python
from auto_pr.shell import run


def test_run_captures_stdout():
    result = run(["echo", "hello"])
    assert result.returncode == 0
    assert result.stdout.strip() == "hello"


def test_run_nonzero_does_not_raise_by_default():
    result = run(["bash", "-c", "exit 3"])
    assert result.returncode == 3
```

- [ ] **Step 2: 运行,确认失败**

Run: `python -m pytest tests/test_shell.py -q`
Expected: FAIL — `ModuleNotFoundError: No module named 'auto_pr.shell'`。

- [ ] **Step 3: 实现 shell.py**

`auto_pr/shell.py`:
```python
import subprocess


def run(cmd, cwd=None, timeout=None, check=False):
    """统一的子进程封装。返回 CompletedProcess(text 模式,捕获 stdout/stderr)。

    所有外部命令(git/gh/claude)都经此调用,测试时 monkeypatch 本函数即可隔离副作用。
    """
    return subprocess.run(
        cmd,
        cwd=cwd,
        timeout=timeout,
        check=check,
        capture_output=True,
        text=True,
    )
```

- [ ] **Step 4: 运行,确认通过**

Run: `python -m pytest tests/test_shell.py -q`
Expected: PASS(2 passed)。

- [ ] **Step 5: Commit**

```bash
git add auto_pr/shell.py tests/test_shell.py
git commit -m "feat: add shell.run subprocess wrapper"
```

---

## Task 3: 配置加载 config.py

**Files:**
- Create: `auto_pr/config.py`, `config.example.toml`
- Test: `tests/test_config.py`

- [ ] **Step 1: 写失败测试**

`tests/test_config.py`:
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
```

- [ ] **Step 2: 运行,确认失败**

Run: `python -m pytest tests/test_config.py -q`
Expected: FAIL — `ModuleNotFoundError: No module named 'auto_pr.config'`。

- [ ] **Step 3: 实现 config.py**

`auto_pr/config.py`:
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


def load_config(path: str) -> Config:
    with open(path, "rb") as f:
        data = tomllib.load(f)

    smtp = data.get("smtp", {})
    run = data.get("run", {})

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
    )

    required = {
        "smtp.host": cfg.smtp_host,
        "smtp.user": cfg.smtp_user,
        "smtp.password": cfg.smtp_password,
        "smtp.to": cfg.to,
    }
    missing = [k for k, v in required.items() if not v]
    if missing:
        raise ValueError(f"config 缺少必填字段: {', '.join(missing)}")
    return cfg
```

- [ ] **Step 4: 运行,确认通过**

Run: `python -m pytest tests/test_config.py -q`
Expected: PASS(2 passed)。

- [ ] **Step 5: 写 config.example.toml**

`config.example.toml`:
```toml
# 复制为 config.toml 并填写;config.toml 已被 .gitignore 忽略。
# chmod 600 config.toml 以保护密钥。
[smtp]
host = ""          # 如 smtp.gmail.com
port = 587
user = ""          # 发件邮箱
password = ""      # app password(不是登录密码)
from = ""          # 留空则用 user
to = ""            # 收件人邮箱

[run]
scan_root = "~/code"
max_per_repo = 3
max_total = 9
fix_timeout_seconds = 1800
# claude_model = ""   # 可选,留空用默认
```

- [ ] **Step 6: Commit**

```bash
git add auto_pr/config.py tests/test_config.py config.example.toml
git commit -m "feat: add config loading with validation"
```

---

## Task 4: 仓库发现 repos.py

**Files:**
- Create: `auto_pr/repos.py`
- Test: `tests/test_repos.py`

`discover_repos` 遍历 `scan_root/*/`,对每个目录:`git -C dir rev-parse --is-inside-work-tree` 判定是否 git;取 `git -C dir remote get-url origin`,用 `parse_github_remote` 解析出 `owner/repo`(非 GitHub 返回 None → 跳过);取默认分支 `git -C dir symbolic-ref refs/remotes/origin/HEAD`(回退 `main`)。

- [ ] **Step 1: 写失败测试(纯函数 parse_github_remote)**

`tests/test_repos.py`:
```python
import auto_pr.repos as repos
from auto_pr.repos import parse_github_remote, discover_repos


def test_parse_github_remote_https():
    assert parse_github_remote("https://github.com/aixia715/reflow.git") == "aixia715/reflow"


def test_parse_github_remote_ssh():
    assert parse_github_remote("git@github.com:aixia715/speed.git") == "aixia715/speed"


def test_parse_github_remote_non_github():
    assert parse_github_remote("https://gitlab.com/foo/bar.git") is None
    assert parse_github_remote("") is None
```

- [ ] **Step 2: 运行,确认失败**

Run: `python -m pytest tests/test_repos.py -q`
Expected: FAIL — `ModuleNotFoundError: No module named 'auto_pr.repos'`。

- [ ] **Step 3: 实现 repos.py**

`auto_pr/repos.py`:
```python
import os
import re
from auto_pr import shell
from auto_pr.models import Repo

_GITHUB_RE = re.compile(r"github\.com[:/]([^/]+)/(.+?)(?:\.git)?$")


def parse_github_remote(url: str) -> str | None:
    if not url:
        return None
    m = _GITHUB_RE.search(url.strip())
    if not m:
        return None
    return f"{m.group(1)}/{m.group(2)}"


def _default_branch(path: str) -> str:
    res = shell.run(
        ["git", "-C", path, "symbolic-ref", "refs/remotes/origin/HEAD"]
    )
    if res.returncode == 0 and res.stdout.strip():
        # refs/remotes/origin/main -> main
        return res.stdout.strip().rsplit("/", 1)[-1]
    return "main"


def discover_repos(scan_root: str) -> list[Repo]:
    repos: list[Repo] = []
    for name in sorted(os.listdir(scan_root)):
        path = os.path.join(scan_root, name)
        if not os.path.isdir(path):
            continue
        is_git = shell.run(
            ["git", "-C", path, "rev-parse", "--is-inside-work-tree"]
        )
        if is_git.returncode != 0 or is_git.stdout.strip() != "true":
            continue
        remote = shell.run(["git", "-C", path, "remote", "get-url", "origin"])
        owner_repo = parse_github_remote(remote.stdout) if remote.returncode == 0 else None
        if not owner_repo:
            continue
        repos.append(
            Repo(
                name=name,
                path=path,
                owner_repo=owner_repo,
                default_branch=_default_branch(path),
            )
        )
    return repos
```

- [ ] **Step 4: 运行,确认通过**

Run: `python -m pytest tests/test_repos.py -q`
Expected: PASS(3 passed)。

- [ ] **Step 5: 写 discover_repos 的测试(mock shell + 临时目录)**

在 `tests/test_repos.py` 追加:
```python
def test_discover_repos_filters_non_github(tmp_path, monkeypatch):
    # 造 3 个子目录
    (tmp_path / "ghrepo").mkdir()
    (tmp_path / "gitlabrepo").mkdir()
    (tmp_path / "plaindir").mkdir()

    def fake_run(cmd, cwd=None, timeout=None, check=False):
        class R:
            returncode = 0
            stdout = ""
            stderr = ""
        r = R()
        path = cmd[2] if cmd[:2] == ["git", "-C"] else ""
        sub = cmd[3:] if len(cmd) > 3 else []
        if sub[:2] == ["rev-parse", "--is-inside-work-tree"]:
            r.returncode = 0 if "plaindir" not in path else 1
            r.stdout = "true" if "plaindir" not in path else ""
        elif sub[:2] == ["remote", "get-url"]:
            if "ghrepo" in path:
                r.stdout = "https://github.com/aixia715/ghrepo.git"
            else:
                r.stdout = "https://gitlab.com/x/gitlabrepo.git"
        elif sub[:1] == ["symbolic-ref"]:
            r.stdout = "refs/remotes/origin/main"
        return r

    monkeypatch.setattr(repos.shell, "run", fake_run)
    found = discover_repos(str(tmp_path))
    names = [r.name for r in found]
    assert names == ["ghrepo"]
    assert found[0].owner_repo == "aixia715/ghrepo"
    assert found[0].default_branch == "main"
```

- [ ] **Step 6: 运行,确认通过**

Run: `python -m pytest tests/test_repos.py -q`
Expected: PASS(4 passed)。

- [ ] **Step 7: Commit**

```bash
git add auto_pr/repos.py tests/test_repos.py
git commit -m "feat: add repo discovery with github remote filtering"
```

---

## Task 5: gh CLI 封装 github.py

**Files:**
- Create: `auto_pr/github.py`
- Test: `tests/test_github.py`

封装的命令:
- `list_open_issues(owner_repo)` → `gh issue list -R <repo> --state open --json number,title,body,labels`
- `ensure_label(owner_repo, label)` → `gh label create <label> -R <repo> --color BFD4F2 --description "auto-pr tried"`(已存在则忽略返回码)
- `find_open_pr_for_issue(owner_repo, number)` → `gh pr list -R <repo> --state open --search "<number> in:body" --json url,body`,正文含 `#<number>` 或 `auto-pr/issue-<number>` 则返回 url
- `add_label(owner_repo, number, label)` → `gh issue edit <number> -R <repo> --add-label <label>`
- `create_pr(owner_repo, head, base, title, body)` → `gh pr create -R <repo> --head <head> --base <base> --title <title> --body <body>`,返回 stdout 中的 PR url

- [ ] **Step 1: 写失败测试**

`tests/test_github.py`:
```python
import json
import auto_pr.github as gh
from auto_pr.models import Issue


def _fake_run_factory(responses):
    """responses: list of (match_substring, returncode, stdout)。按顺序匹配第一个子串命中的。"""
    def fake_run(cmd, cwd=None, timeout=None, check=False):
        joined = " ".join(cmd)
        for sub, rc, out in responses:
            if sub in joined:
                class R:
                    returncode = rc
                    stdout = out
                    stderr = ""
                return R()
        class R:
            returncode = 0
            stdout = ""
            stderr = ""
        return R()
    return fake_run


def test_list_open_issues_parses_json(monkeypatch):
    payload = json.dumps([
        {"number": 12, "title": "t1", "body": "b1",
         "labels": [{"name": "bug"}, {"name": "auto-pr-tried"}]},
        {"number": 7, "title": "t2", "body": "b2", "labels": []},
    ])
    monkeypatch.setattr(gh.shell, "run",
                        _fake_run_factory([("issue list", 0, payload)]))
    issues = gh.list_open_issues("aixia715/reflow")
    assert len(issues) == 2
    assert issues[0].number == 12
    assert "auto-pr-tried" in issues[0].labels
    assert issues[1].labels == []


def test_find_open_pr_for_issue_match(monkeypatch):
    payload = json.dumps([{"url": "https://github.com/x/y/pull/9",
                           "body": "fixes #12"}])
    monkeypatch.setattr(gh.shell, "run",
                        _fake_run_factory([("pr list", 0, payload)]))
    assert gh.find_open_pr_for_issue("x/y", 12) == "https://github.com/x/y/pull/9"


def test_find_open_pr_for_issue_no_match(monkeypatch):
    payload = json.dumps([{"url": "https://github.com/x/y/pull/9",
                           "body": "unrelated"}])
    monkeypatch.setattr(gh.shell, "run",
                        _fake_run_factory([("pr list", 0, payload)]))
    assert gh.find_open_pr_for_issue("x/y", 12) is None


def test_create_pr_returns_url(monkeypatch):
    monkeypatch.setattr(gh.shell, "run", _fake_run_factory(
        [("pr create", 0, "https://github.com/x/y/pull/15\n")]))
    url = gh.create_pr("x/y", head="auto-pr/issue-3", base="main",
                       title="fix", body="Closes #3")
    assert url == "https://github.com/x/y/pull/15"
```

- [ ] **Step 2: 运行,确认失败**

Run: `python -m pytest tests/test_github.py -q`
Expected: FAIL — `ModuleNotFoundError: No module named 'auto_pr.github'`。

- [ ] **Step 3: 实现 github.py**

`auto_pr/github.py`:
```python
import json
from auto_pr import shell
from auto_pr.models import Issue

TRIED_LABEL = "auto-pr-tried"


def list_open_issues(owner_repo: str) -> list[Issue]:
    res = shell.run([
        "gh", "issue", "list", "-R", owner_repo, "--state", "open",
        "--limit", "100", "--json", "number,title,body,labels",
    ])
    if res.returncode != 0 or not res.stdout.strip():
        return []
    data = json.loads(res.stdout)
    issues = []
    for it in data:
        labels = [lbl["name"] for lbl in it.get("labels", [])]
        issues.append(Issue(
            number=it["number"],
            title=it.get("title", ""),
            body=it.get("body") or "",
            labels=labels,
        ))
    return issues


def ensure_label(owner_repo: str, label: str = TRIED_LABEL) -> None:
    # 已存在时 gh 返回非 0,忽略即可。
    shell.run([
        "gh", "label", "create", label, "-R", owner_repo,
        "--color", "BFD4F2", "--description", "auto-pr attempted this issue",
    ])


def find_open_pr_for_issue(owner_repo: str, number: int) -> str | None:
    res = shell.run([
        "gh", "pr", "list", "-R", owner_repo, "--state", "open",
        "--search", f"{number} in:body", "--json", "url,body",
    ])
    if res.returncode != 0 or not res.stdout.strip():
        return None
    needle_hash = f"#{number}"
    needle_branch = f"auto-pr/issue-{number}"
    for pr in json.loads(res.stdout):
        body = pr.get("body") or ""
        if needle_hash in body or needle_branch in body:
            return pr["url"]
    return None


def add_label(owner_repo: str, number: int, label: str = TRIED_LABEL) -> None:
    shell.run([
        "gh", "issue", "edit", str(number), "-R", owner_repo,
        "--add-label", label,
    ])


def create_pr(owner_repo: str, head: str, base: str, title: str, body: str) -> str:
    res = shell.run([
        "gh", "pr", "create", "-R", owner_repo,
        "--head", head, "--base", base,
        "--title", title, "--body", body,
    ])
    if res.returncode != 0:
        raise RuntimeError(f"gh pr create 失败: {res.stderr.strip()}")
    # stdout 末行通常是 PR url
    for line in reversed(res.stdout.strip().splitlines()):
        if line.startswith("http"):
            return line.strip()
    raise RuntimeError(f"无法从 gh 输出解析 PR url: {res.stdout!r}")
```

- [ ] **Step 4: 运行,确认通过**

Run: `python -m pytest tests/test_github.py -q`
Expected: PASS(4 passed)。

- [ ] **Step 5: Commit**

```bash
git add auto_pr/github.py tests/test_github.py
git commit -m "feat: add gh CLI wrappers"
```

---

## Task 6: 分类 classify.py

**Files:**
- Create: `auto_pr/classify.py`
- Test: `tests/test_classify.py`

`classify` 用 Claude 对一个仓库的候选 issue 分类。`build_prompt` 拼 prompt;`parse_classification` 从 Claude 文本输出中抽取 JSON(容忍 ```json 代码围栏)并构造 `Classification`;`classify` 调 `claude -p <prompt>` 并解析。

- [ ] **Step 1: 写失败测试(纯解析逻辑)**

`tests/test_classify.py`:
```python
import auto_pr.classify as classify
from auto_pr.classify import build_prompt, parse_classification, classify as do_classify
from auto_pr.models import Issue, Repo


def test_build_prompt_includes_issue_numbers():
    issues = [Issue(12, "Fix crash", "stack trace...", []),
              Issue(7, "Make it better", "vague", [])]
    prompt = build_prompt(issues)
    assert "#12" in prompt
    assert "#7" in prompt
    assert "JSON" in prompt


def test_parse_classification_plain_json():
    text = '{"fixable": [{"number": 12, "order": 1, "depends_on": null, "reason": "clear"}], "skipped": [{"number": 7, "reason": "vague", "needs_clarification": "which metric?"}]}'
    cls = parse_classification(text)
    assert cls.fixable[0].number == 12
    assert cls.fixable[0].depends_on is None
    assert cls.skipped[0].needs_clarification == "which metric?"


def test_parse_classification_with_code_fence():
    text = 'Sure, here:\n```json\n{"fixable": [], "skipped": []}\n```\nDone.'
    cls = parse_classification(text)
    assert cls.fixable == []
    assert cls.skipped == []


def test_classify_calls_claude(monkeypatch):
    repo = Repo("reflow", "/x/reflow", "aixia715/reflow", "main")
    issues = [Issue(12, "t", "b", [])]

    def fake_run(cmd, cwd=None, timeout=None, check=False):
        assert cmd[0] == "claude"
        class R:
            returncode = 0
            stdout = '{"fixable": [{"number": 12, "order": 1, "depends_on": null, "reason": "ok"}], "skipped": []}'
            stderr = ""
        return R()

    monkeypatch.setattr(classify.shell, "run", fake_run)
    cls = do_classify(repo, issues, model=None)
    assert cls.fixable[0].number == 12
```

- [ ] **Step 2: 运行,确认失败**

Run: `python -m pytest tests/test_classify.py -q`
Expected: FAIL — `ModuleNotFoundError: No module named 'auto_pr.classify'`。

- [ ] **Step 3: 实现 classify.py**

`auto_pr/classify.py`:
```python
import json
import re
from auto_pr import shell
from auto_pr.models import Issue, Repo, FixableItem, SkippedItem, Classification

_FENCE_RE = re.compile(r"```(?:json)?\s*(\{.*?\})\s*```", re.DOTALL)
_OBJ_RE = re.compile(r"\{.*\}", re.DOTALL)

PROMPT_TEMPLATE = """你是一个严谨的工程分类助手。下面是某个 GitHub 仓库的若干开放 issue。

请挑出**描述清晰、范围明确、可安全自动修复**的 issue;跳过模糊、有争议、或需要大量重构的。
对挑出的 issue,按**技术执行顺序**排序(先做底层/被依赖的,再做依赖方),并标注依赖关系。

只输出一个 JSON 对象,不要任何额外文字,格式:
{{
  "fixable": [
    {{"number": <int>, "order": <int 从1起>, "depends_on": <int 或 null>, "reason": "为什么清晰可做"}}
  ],
  "skipped": [
    {{"number": <int>, "reason": "为什么跳过", "needs_clarification": "还需要明确什么"}}
  ]
}}

issue 列表:
{issues}
"""


def build_prompt(issues: list[Issue]) -> str:
    blocks = []
    for it in issues:
        body = (it.body or "").strip()
        if len(body) > 2000:
            body = body[:2000] + "…(截断)"
        blocks.append(f"### #{it.number} {it.title}\n{body}")
    return PROMPT_TEMPLATE.format(issues="\n\n".join(blocks))


def _extract_json(text: str) -> dict:
    m = _FENCE_RE.search(text)
    if m:
        return json.loads(m.group(1))
    m = _OBJ_RE.search(text)
    if m:
        return json.loads(m.group(0))
    raise ValueError(f"无法从 Claude 输出解析 JSON: {text[:200]!r}")


def parse_classification(text: str) -> Classification:
    data = _extract_json(text)
    fixable = [
        FixableItem(
            number=int(f["number"]),
            order=int(f.get("order", i + 1)),
            depends_on=(int(f["depends_on"]) if f.get("depends_on") is not None else None),
            reason=f.get("reason", ""),
        )
        for i, f in enumerate(data.get("fixable", []))
    ]
    fixable.sort(key=lambda x: x.order)
    skipped = [
        SkippedItem(
            number=int(s["number"]),
            reason=s.get("reason", ""),
            needs_clarification=s.get("needs_clarification", ""),
        )
        for s in data.get("skipped", [])
    ]
    return Classification(fixable=fixable, skipped=skipped)


def classify(repo: Repo, issues: list[Issue], model: str | None = None) -> Classification:
    cmd = ["claude", "-p", build_prompt(issues)]
    if model:
        cmd += ["--model", model]
    res = shell.run(cmd, cwd=repo.path, timeout=600)
    if res.returncode != 0:
        raise RuntimeError(f"claude 分类失败({repo.name}): {res.stderr.strip()}")
    return parse_classification(res.stdout)
```

- [ ] **Step 4: 运行,确认通过**

Run: `python -m pytest tests/test_classify.py -q`
Expected: PASS(4 passed)。

- [ ] **Step 5: Commit**

```bash
git add auto_pr/classify.py tests/test_classify.py
git commit -m "feat: add Claude-based issue classification"
```

---

## Task 7: 轮转名额分配 planning.py

**Files:**
- Create: `auto_pr/planning.py`
- Test: `tests/test_planning.py`

`allocate` 输入各仓库的 `Classification` 和仓库列表,做轮转:第 r 轮取每个仓库 `fixable` 中第 r 个(按 order 已排序),直到达到 `max_total` 或每仓库 `max_per_repo`。保持仓库内顺序(依赖随 order 自然在前)。

- [ ] **Step 1: 写失败测试**

`tests/test_planning.py`:
```python
from auto_pr.planning import allocate
from auto_pr.models import Repo, FixableItem, SkippedItem, Classification


def _repo(name):
    return Repo(name, f"/x/{name}", f"o/{name}", "main")


def _cls(numbers):
    fx = [FixableItem(number=n, order=i + 1, depends_on=None, reason="")
          for i, n in enumerate(numbers)]
    return Classification(fixable=fx, skipped=[])


def test_round_robin_distribution():
    repos = [_repo("a"), _repo("b"), _repo("c")]
    classifications = {
        "a": _cls([1, 2, 3, 4]),   # 4 个,但每仓库上限 3
        "b": _cls([10, 11]),
        "c": _cls([20, 21, 22, 23]),
    }
    planned = allocate(classifications, repos, max_per_repo=3, max_total=9)
    # 轮转顺序:a1,b10,c20, a2,b11,c21, a3,(b 用完),c22  -> 凑满? 共 8 个(b 只有2)
    seq = [(p.repo.name, p.item.number) for p in planned]
    assert seq == [
        ("a", 1), ("b", 10), ("c", 20),
        ("a", 2), ("b", 11), ("c", 21),
        ("a", 3), ("c", 22),
    ]
    # a 被截到 3 个(不含 4),c 被 max_total 截到 3 个(不含 23)
    assert ("a", 4) not in seq
    assert ("c", 23) not in seq


def test_max_total_caps():
    repos = [_repo("a"), _repo("b"), _repo("c"), _repo("d")]
    classifications = {r.name: _cls([1, 2, 3]) for r in repos}  # 4*3=12 可选
    planned = allocate(classifications, repos, max_per_repo=3, max_total=9)
    assert len(planned) == 9


def test_repo_order_preserved_within_repo():
    repos = [_repo("a")]
    classifications = {"a": _cls([5, 6, 7])}
    planned = allocate(classifications, repos, max_per_repo=3, max_total=9)
    assert [p.item.number for p in planned] == [5, 6, 7]
```

- [ ] **Step 2: 运行,确认失败**

Run: `python -m pytest tests/test_planning.py -q`
Expected: FAIL — `ModuleNotFoundError: No module named 'auto_pr.planning'`。

- [ ] **Step 3: 实现 planning.py**

`auto_pr/planning.py`:
```python
from auto_pr.models import Repo, Classification, PlannedItem


def allocate(classifications: dict[str, Classification],
             repos: list[Repo],
             max_per_repo: int,
             max_total: int) -> list[PlannedItem]:
    """轮转分配:每轮从每个仓库取下一个 fixable(按 order),直到 max_total
    或所有仓库都已取满 max_per_repo / 取空。保持仓库内 order 顺序。"""
    # 每个仓库已排序的 fixable(parse_classification 已按 order 排序)
    queues = {r.name: list(classifications.get(r.name).fixable
                           if classifications.get(r.name) else [])
              for r in repos}
    taken = {r.name: 0 for r in repos}
    planned: list[PlannedItem] = []
    repo_by_name = {r.name: r for r in repos}

    max_rounds = max_per_repo
    for round_idx in range(max_rounds):
        for r in repos:
            if len(planned) >= max_total:
                return planned
            q = queues[r.name]
            if round_idx < len(q) and taken[r.name] < max_per_repo:
                planned.append(PlannedItem(repo=repo_by_name[r.name],
                                           item=q[round_idx]))
                taken[r.name] += 1
    return planned
```

- [ ] **Step 4: 运行,确认通过**

Run: `python -m pytest tests/test_planning.py -q`
Expected: PASS(3 passed)。

- [ ] **Step 5: Commit**

```bash
git add auto_pr/planning.py tests/test_planning.py
git commit -m "feat: add round-robin quota allocation"
```

---

## Task 8: 修复流程 fix.py

**Files:**
- Create: `auto_pr/fix.py`
- Test: `tests/test_fix.py`

`fix_issue` 步骤:确定 base 分支(若 `depends_on` 在 `branch_of` 中则用之,否则 `repo.default_branch`)→ `git -C repo.path worktree add -b auto-pr/issue-N <wt_path> <base>` → 在 `<wt_path>` 跑 `claude -p <fix_prompt> --dangerously-skip-permissions`,解析 JSON 报告 → 若 `success && tests_passed`:`git add -A`、`commit`、`push -u origin <branch>`、`gh pr create`,记 `branch_of[N]=branch`,status=fixed;否则 status=failed →无论如何 `ensure_label`+`add_label` 打 tried 标签 → finally:`worktree remove --force` 清理 → 返回 `ResultRow`。

测试聚焦编排:mock `shell.run`(git/claude/push)与 `github` 的 create_pr/add_label/ensure_label,验证成功路径建 PR、失败路径不建 PR、依赖路径用对 base、worktree 始终被清理。

- [ ] **Step 1: 写失败测试**

`tests/test_fix.py`:
```python
import json
import auto_pr.fix as fix
from auto_pr.models import Repo, FixableItem


def _repo():
    return Repo("reflow", "/x/reflow", "aixia715/reflow", "main")


class _Recorder:
    def __init__(self, claude_report):
        self.calls = []
        self.claude_report = claude_report

    def run(self, cmd, cwd=None, timeout=None, check=False):
        self.calls.append(cmd)
        class R:
            returncode = 0
            stdout = ""
            stderr = ""
        r = R()
        if cmd[0] == "claude":
            r.stdout = json.dumps(self.claude_report)
        return r


def _patch(monkeypatch, rec):
    monkeypatch.setattr(fix.shell, "run", rec.run)
    created = {}
    monkeypatch.setattr(fix.github, "ensure_label", lambda *a, **k: None)
    monkeypatch.setattr(fix.github, "add_label", lambda *a, **k: created.setdefault("labeled", []).append(a))
    monkeypatch.setattr(fix.github, "create_pr",
                        lambda owner_repo, head, base, title, body: created.setdefault("pr", (head, base)) or "https://github.com/x/y/pull/1")
    return created


def test_fix_success_creates_pr(monkeypatch, tmp_path):
    rec = _Recorder({"success": True, "tests_passed": True,
                     "test_command": "pytest", "summary": "fixed bug", "notes": ""})
    created = _patch(monkeypatch, rec)
    item = FixableItem(number=12, order=1, depends_on=None, reason="clear")
    branch_of = {}
    row = fix.fix_issue(_repo(), item, str(tmp_path), branch_of, timeout=60)
    assert row.status == "fixed"
    assert row.pr_url == "https://github.com/x/y/pull/1"
    assert created["pr"] == ("auto-pr/issue-12", "main")
    assert branch_of[12] == "auto-pr/issue-12"
    # 清理:有 worktree remove 调用
    assert any(c[:4] == ["git", "-C", "/x/reflow", "worktree"] and "remove" in c for c in rec.calls)


def test_fix_failed_tests_no_pr(monkeypatch, tmp_path):
    rec = _Recorder({"success": True, "tests_passed": False,
                     "test_command": "pytest", "summary": "", "notes": "2 failing"})
    created = _patch(monkeypatch, rec)
    item = FixableItem(number=12, order=1, depends_on=None, reason="clear")
    row = fix.fix_issue(_repo(), item, str(tmp_path), {}, timeout=60)
    assert row.status == "failed"
    assert "pr" not in created
    assert row.pr_url is None


def test_fix_dependency_uses_dep_branch_as_base(monkeypatch, tmp_path):
    rec = _Recorder({"success": True, "tests_passed": True,
                     "test_command": "pytest", "summary": "ok", "notes": ""})
    created = _patch(monkeypatch, rec)
    item = FixableItem(number=15, order=2, depends_on=12, reason="depends")
    branch_of = {12: "auto-pr/issue-12"}
    row = fix.fix_issue(_repo(), item, str(tmp_path), branch_of, timeout=60)
    assert row.status == "fixed"
    assert created["pr"] == ("auto-pr/issue-15", "auto-pr/issue-12")
```

- [ ] **Step 2: 运行,确认失败**

Run: `python -m pytest tests/test_fix.py -q`
Expected: FAIL — `ModuleNotFoundError: No module named 'auto_pr.fix'`。

- [ ] **Step 3: 实现 fix.py**

`auto_pr/fix.py`:
```python
import json
import os
import re
from auto_pr import shell, github
from auto_pr.models import Repo, FixableItem, ResultRow

_FENCE_RE = re.compile(r"```(?:json)?\s*(\{.*?\})\s*```", re.DOTALL)
_OBJ_RE = re.compile(r"\{.*\}", re.DOTALL)

FIX_PROMPT = """这个仓库有一个 GitHub issue 需要你修复。

issue #{number}: {title}
{body}

请:
1. 修改代码解决该 issue。
2. 自行探测并运行该项目的测试,确保相关测试通过。
3. 不要执行 git commit/push,只把改动留在工作区(脚本会统一提交)。

完成后**只输出一个 JSON 对象**,格式:
{{"success": true/false, "tests_passed": true/false, "test_command": "你跑的测试命令", "summary": "改了什么", "notes": "失败原因或备注"}}
"""


def _extract_json(text: str) -> dict:
    m = _FENCE_RE.search(text)
    if m:
        return json.loads(m.group(1))
    m = _OBJ_RE.search(text)
    if m:
        return json.loads(m.group(0))
    raise ValueError(f"无法解析 Claude 修复报告: {text[:200]!r}")


def _git(repo_path, *args):
    return shell.run(["git", "-C", repo_path, *args])


def fix_issue(repo: Repo, item: FixableItem, work_root: str,
              branch_of: dict, timeout: int) -> ResultRow:
    number = item.number
    branch = f"auto-pr/issue-{number}"
    base = branch_of.get(item.depends_on, repo.default_branch) if item.depends_on else repo.default_branch
    wt_path = os.path.join(work_root, f"{repo.name}-issue-{number}")
    title_fallback = f"issue #{number}"

    github.ensure_label(repo.owner_repo)
    status = "failed"
    note = ""
    pr_url = None

    try:
        os.makedirs(work_root, exist_ok=True)
        # 拉取最新,确保 base 是最新的
        _git(repo.path, "fetch", "origin")
        add = _git(repo.path, "worktree", "add", "-b", branch, wt_path, base)
        if add.returncode != 0:
            return ResultRow(repo=repo.name, number=number, title=title_fallback,
                             status="failed", note=f"worktree 创建失败: {add.stderr.strip()}")

        prompt = FIX_PROMPT.format(number=number, title=item.reason, body="")
        cmd = ["claude", "-p", prompt, "--dangerously-skip-permissions"]
        res = shell.run(cmd, cwd=wt_path, timeout=timeout)
        if res.returncode != 0:
            note = f"claude 修复失败: {res.stderr.strip()}"
        else:
            try:
                report = _extract_json(res.stdout)
            except ValueError as e:
                report = {"success": False, "tests_passed": False, "notes": str(e)}

            if report.get("success") and report.get("tests_passed"):
                _git(wt_path, "add", "-A")
                commit_msg = f"fix: resolve #{number}\n\n{report.get('summary', '')}"
                _git(wt_path, "commit", "-m", commit_msg)
                push = _git(wt_path, "push", "-u", "origin", branch)
                if push.returncode != 0:
                    note = f"push 失败: {push.stderr.strip()}"
                else:
                    body = f"Closes #{number}\n\n{report.get('summary', '')}"
                    if item.depends_on:
                        body += f"\n\n依赖 #{item.depends_on}(基于其分支)。"
                    pr_url = github.create_pr(repo.owner_repo, head=branch,
                                              base=base, title=f"fix: #{number}", body=body)
                    branch_of[number] = branch
                    status = "fixed"
                    note = report.get("summary", "")
            else:
                note = report.get("notes") or "测试未通过"
    except Exception as e:  # noqa: BLE001 — 单 issue 失败不应中断整体
        note = f"异常: {e}"
    finally:
        # 始终清理 worktree(失败/成功都清)
        _git(repo.path, "worktree", "remove", wt_path, "--force")
        github.add_label(repo.owner_repo, number)

    return ResultRow(repo=repo.name, number=number, title=title_fallback,
                     status=status, note=note, pr_url=pr_url)
```

> 注:`fix_issue` 用 `item.reason` 作为 prompt 里的标题/正文占位;真实 issue 标题/正文由 orchestrator 在调用前并入(见 Task 10,通过 `issue_lookup` 传 title/body)。为保持 Task 独立可测,这里先用 reason;Task 10 会把完整 title/body 注入。

- [ ] **Step 4: 运行,确认通过**

Run: `python -m pytest tests/test_fix.py -q`
Expected: PASS(3 passed)。

- [ ] **Step 5: Commit**

```bash
git add auto_pr/fix.py tests/test_fix.py
git commit -m "feat: add isolated worktree fix flow"
```

---

## Task 9: 邮件汇总 email_report.py

**Files:**
- Create: `auto_pr/email_report.py`
- Test: `tests/test_email_report.py`

`build_html(stats, rows)` 生成含总览 + 表格的 HTML;`send_email(config, subject, html)` 用 `smtplib.SMTP` + STARTTLS 发送。

- [ ] **Step 1: 写失败测试**

`tests/test_email_report.py`:
```python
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
```

- [ ] **Step 2: 运行,确认失败**

Run: `python -m pytest tests/test_email_report.py -q`
Expected: FAIL — `ModuleNotFoundError: No module named 'auto_pr.email_report'`。

- [ ] **Step 3: 实现 email_report.py**

`auto_pr/email_report.py`:
```python
import html as _html
import smtplib
from email.message import EmailMessage
from collections import defaultdict
from auto_pr.config import Config
from auto_pr.models import ResultRow

_STATUS_LABEL = {
    "fixed": "✅ 已修并提 PR",
    "would_fix": "🔍 将会修复(dry-run,未实际改动)",
    "skipped": "⏭️ 跳过",
    "failed": "❌ 修复失败",
    "deferred": "⏸️ 本次未处理",
}


def build_html(stats: dict, rows: list[ResultRow]) -> str:
    def esc(s):
        return _html.escape(str(s or ""))

    would = stats.get("would_fix", 0)
    would_html = f"将修复(dry-run) <b>{would}</b>、" if would else ""
    overview = (
        f"<p>扫描 <b>{stats.get('repos', 0)}</b> 个仓库,"
        f"共 <b>{stats.get('issues', 0)}</b> 个开放 issue。"
        f"本次修复 <b>{stats.get('fixed', 0)}</b>、"
        f"{would_html}"
        f"跳过 <b>{stats.get('skipped', 0)}</b>、"
        f"失败 <b>{stats.get('failed', 0)}</b>、"
        f"未处理 <b>{stats.get('deferred', 0)}</b>。</p>"
    )

    by_repo = defaultdict(list)
    for r in rows:
        by_repo[r.repo].append(r)

    parts = ["<html><body>", "<h2>auto-pr 每日汇总</h2>", overview]
    for repo in sorted(by_repo):
        parts.append(f"<h3>{esc(repo)}</h3>")
        parts.append('<table border="1" cellpadding="6" cellspacing="0">')
        parts.append("<tr><th>Issue</th><th>状态</th><th>备注</th></tr>")
        for r in by_repo[repo]:
            label = _STATUS_LABEL.get(r.status, r.status)
            if r.pr_url:
                note = f'<a href="{esc(r.pr_url)}">{esc(r.pr_url)}</a>'
            else:
                note = esc(r.note)
            parts.append(
                f"<tr><td>#{r.number} {esc(r.title)}</td>"
                f"<td>{esc(label)}</td><td>{note}</td></tr>"
            )
        parts.append("</table>")
    parts.append("</body></html>")
    return "\n".join(parts)


def send_email(config: Config, subject: str, html_body: str) -> None:
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = config.smtp_from
    msg["To"] = config.to
    msg.set_content("此邮件为 HTML 格式,请用支持 HTML 的客户端查看。")
    msg.add_alternative(html_body, subtype="html")

    with smtplib.SMTP(config.smtp_host, config.smtp_port, timeout=60) as smtp:
        smtp.starttls()
        smtp.login(config.smtp_user, config.smtp_password)
        smtp.send_message(msg)
```

- [ ] **Step 4: 运行,确认通过**

Run: `python -m pytest tests/test_email_report.py -q`
Expected: PASS(2 passed)。

- [ ] **Step 5: Commit**

```bash
git add auto_pr/email_report.py tests/test_email_report.py
git commit -m "feat: add HTML email report via smtplib"
```

---

## Task 10: 编排 orchestrator.py + run.py

**Files:**
- Create: `auto_pr/orchestrator.py`, `run.py`
- Test: `tests/test_orchestrator.py`

`run(config_path)` 流程:加载 config → `discover_repos` → 每仓库 `list_open_issues`,过滤掉含 `auto-pr-tried` 标签的及 `find_open_pr_for_issue` 命中的 → `classify` 得到各仓库分类 → `allocate` 得到 planned → 逐个 `fix_issue`(把 issue 的真实 title/body 注入)→ 收集 ResultRow(含被跳过的 skipped 与超额 deferred)→ `build_html` + `send_email` → 写日志。单测 mock 所有外部模块,验证串联与结果分类正确。

> 关于 title/body 注入:`fix.fix_issue` 的签名扩展为接受可选 `issue: Issue | None`。orchestrator 持有 number→Issue 映射,调用时传入。下面 Step 3 同时给出 `fix.py` 的最小修改。

- [ ] **Step 1: 写失败测试**

`tests/test_orchestrator.py`:
```python
import auto_pr.orchestrator as orch
from auto_pr.models import (
    Repo, Issue, FixableItem, SkippedItem, Classification, PlannedItem, ResultRow,
)


def test_run_end_to_end_with_stubs(monkeypatch, tmp_path):
    cfg = type("C", (), {})()
    cfg.scan_root = "/code"; cfg.max_per_repo = 3; cfg.max_total = 9
    cfg.fix_timeout_seconds = 60; cfg.claude_model = None
    cfg.smtp_host = "h"; cfg.to = "t"
    monkeypatch.setattr(orch, "load_config", lambda p: cfg)

    repo = Repo("reflow", "/code/reflow", "o/reflow", "main")
    monkeypatch.setattr(orch, "discover_repos", lambda root: [repo])

    issues = [
        Issue(12, "Fix crash", "trace", []),
        Issue(7, "Vague", "?", []),
        Issue(99, "Already tried", "x", ["auto-pr-tried"]),  # 应被标签过滤
    ]
    monkeypatch.setattr(orch.github, "list_open_issues", lambda r: issues)
    monkeypatch.setattr(orch.github, "find_open_pr_for_issue", lambda r, n: None)

    cls = Classification(
        fixable=[FixableItem(12, 1, None, "clear")],
        skipped=[SkippedItem(7, "vague", "哪个场景?")],
    )
    monkeypatch.setattr(orch, "classify", lambda repo, iss, model=None: cls)

    def fake_fix(repo, item, work_root, branch_of, timeout, issue=None):
        return ResultRow(repo.name, item.number, issue.title if issue else "",
                         "fixed", "done", "http://pr/1")
    monkeypatch.setattr(orch, "fix_issue", fake_fix)

    captured = {}
    monkeypatch.setattr(orch, "build_html", lambda stats, rows: (captured.update(stats=stats, rows=rows), "<html>")[1])
    monkeypatch.setattr(orch, "send_email", lambda config, subject, html: captured.update(sent=True))

    orch.run("dummy-path", work_root=str(tmp_path), log_dir=str(tmp_path))

    assert captured["sent"] is True
    statuses = {(r.number, r.status) for r in captured["rows"]}
    assert (12, "fixed") in statuses     # 被修
    assert (7, "skipped") in statuses    # 被跳过并带说明
    assert all(r.number != 99 for r in captured["rows"])  # 标签过滤掉
    assert captured["stats"]["fixed"] == 1
    assert captured["stats"]["skipped"] == 1


def test_run_dry_run_does_not_fix(monkeypatch, tmp_path):
    cfg = type("C", (), {})()
    cfg.scan_root = "/code"; cfg.max_per_repo = 3; cfg.max_total = 9
    cfg.fix_timeout_seconds = 60; cfg.claude_model = None
    cfg.smtp_host = "h"; cfg.to = "t"
    monkeypatch.setattr(orch, "load_config", lambda p: cfg)

    repo = Repo("reflow", "/code/reflow", "o/reflow", "main")
    monkeypatch.setattr(orch, "discover_repos", lambda root: [repo])
    issues = [Issue(12, "Fix crash", "trace", [])]
    monkeypatch.setattr(orch.github, "list_open_issues", lambda r: issues)
    monkeypatch.setattr(orch.github, "find_open_pr_for_issue", lambda r, n: None)
    cls = Classification(fixable=[FixableItem(12, 1, None, "clear")], skipped=[])
    monkeypatch.setattr(orch, "classify", lambda repo, iss, model=None: cls)

    def boom(*a, **k):
        raise AssertionError("dry-run 不应调用 fix_issue")
    monkeypatch.setattr(orch, "fix_issue", boom)

    captured = {}
    monkeypatch.setattr(orch, "build_html", lambda stats, rows: (captured.update(stats=stats, rows=rows), "<html>")[1])
    monkeypatch.setattr(orch, "send_email", lambda config, subject, html: captured.update(subject=subject))

    orch.run("dummy", work_root=str(tmp_path), log_dir=str(tmp_path), dry_run=True)

    assert any(r.status == "would_fix" and r.number == 12 for r in captured["rows"])
    assert captured["stats"]["would_fix"] == 1
    assert captured["stats"]["fixed"] == 0
    assert "DRY-RUN" in captured["subject"]
```

- [ ] **Step 2: 运行,确认失败**

Run: `python -m pytest tests/test_orchestrator.py -q`
Expected: FAIL — `ModuleNotFoundError: No module named 'auto_pr.orchestrator'`。

- [ ] **Step 3a: 扩展 fix.fix_issue 接受 issue 参数**

修改 `auto_pr/fix.py` 的函数签名与 prompt 注入:

把
```python
def fix_issue(repo: Repo, item: FixableItem, work_root: str,
              branch_of: dict, timeout: int) -> ResultRow:
```
改为
```python
def fix_issue(repo: Repo, item: FixableItem, work_root: str,
              branch_of: dict, timeout: int, issue=None) -> ResultRow:
```

并把 prompt 构造从
```python
        prompt = FIX_PROMPT.format(number=number, title=item.reason, body="")
```
改为
```python
        title = issue.title if issue is not None else item.reason
        body = issue.body if issue is not None else ""
        prompt = FIX_PROMPT.format(number=number, title=title, body=body)
        title_fallback = title
```

(同时把开头的 `title_fallback = f"issue #{number}"` 保留为默认;成功/失败时 `ResultRow.title` 用 `title_fallback`。)

- [ ] **Step 3b: 运行 fix 既有测试确认未回归**

Run: `python -m pytest tests/test_fix.py -q`
Expected: PASS(3 passed,issue 默认 None 时行为不变)。

- [ ] **Step 3c: 实现 orchestrator.py**

`auto_pr/orchestrator.py`:
```python
import os
import datetime
import traceback
from auto_pr.config import load_config
from auto_pr.repos import discover_repos
from auto_pr import github
from auto_pr.classify import classify
from auto_pr.planning import allocate
from auto_pr.fix import fix_issue
from auto_pr.email_report import build_html, send_email
from auto_pr.github import TRIED_LABEL
from auto_pr.models import ResultRow

DEFAULT_CONFIG = os.path.join(os.path.dirname(os.path.dirname(__file__)), "config.toml")
DEFAULT_WORK = os.path.join(os.path.dirname(os.path.dirname(__file__)), "work")
DEFAULT_LOGS = os.path.join(os.path.dirname(os.path.dirname(__file__)), "logs")


def _log(log_dir, msg):
    os.makedirs(log_dir, exist_ok=True)
    stamp = datetime.datetime.now().isoformat(timespec="seconds")
    line = f"[{stamp}] {msg}\n"
    with open(os.path.join(log_dir, datetime.date.today().isoformat() + ".log"), "a") as f:
        f.write(line)


def run(config_path: str = DEFAULT_CONFIG, work_root: str = DEFAULT_WORK,
        log_dir: str = DEFAULT_LOGS, dry_run: bool = False) -> None:
    cfg = load_config(config_path)
    repos = discover_repos(cfg.scan_root)
    _log(log_dir, f"发现 {len(repos)} 个 GitHub 仓库" + ("(dry-run)" if dry_run else ""))

    rows: list[ResultRow] = []
    classifications = {}
    issue_lookup = {}           # (repo_name, number) -> Issue
    total_open = 0

    for repo in repos:
        try:
            issues = github.list_open_issues(repo.owner_repo)
        except Exception as e:  # noqa: BLE001
            _log(log_dir, f"{repo.name} 列 issue 失败: {e}")
            continue
        total_open += len(issues)
        candidates = []
        for it in issues:
            issue_lookup[(repo.name, it.number)] = it
            if TRIED_LABEL in it.labels:
                continue
            if github.find_open_pr_for_issue(repo.owner_repo, it.number):
                continue
            candidates.append(it)
        if not candidates:
            classifications[repo.name] = None
            continue
        try:
            classifications[repo.name] = classify(repo, candidates, model=cfg.claude_model)
        except Exception as e:  # noqa: BLE001
            classifications[repo.name] = None
            rows.append(ResultRow(repo.name, 0, "(分类失败)", "failed", str(e)))
            _log(log_dir, f"{repo.name} 分类失败: {e}")

    # 跳过项进表
    for repo in repos:
        cls = classifications.get(repo.name)
        if not cls:
            continue
        for sk in cls.skipped:
            it = issue_lookup.get((repo.name, sk.number))
            title = it.title if it else ""
            note = f"需明确:{sk.needs_clarification}" if sk.needs_clarification else sk.reason
            rows.append(ResultRow(repo.name, sk.number, title, "skipped", note))

    planned = allocate(classifications, repos, cfg.max_per_repo, cfg.max_total)
    planned_keys = {(p.repo.name, p.item.number) for p in planned}

    # 超额未处理的 fixable -> deferred
    for repo in repos:
        cls = classifications.get(repo.name)
        if not cls:
            continue
        for fx in cls.fixable:
            if (repo.name, fx.number) not in planned_keys:
                it = issue_lookup.get((repo.name, fx.number))
                rows.append(ResultRow(repo.name, fx.number, it.title if it else "",
                                      "deferred", "本次名额已满,下次优先"))

    branch_of: dict[int, str] = {}
    for p in planned:
        issue = issue_lookup.get((p.repo.name, p.item.number))
        if dry_run:
            # dry-run:不改代码、不 push、不提 PR、不打标签,只记录"本会修复"。
            row = ResultRow(p.repo.name, p.item.number,
                            issue.title if issue else "", "would_fix",
                            f"理由:{p.item.reason}")
            rows.append(row)
            _log(log_dir, f"{p.repo.name}#{p.item.number} -> would_fix (dry-run)")
            continue
        try:
            row = fix_issue(p.repo, p.item, work_root, branch_of,
                            cfg.fix_timeout_seconds, issue=issue)
        except Exception as e:  # noqa: BLE001
            row = ResultRow(p.repo.name, p.item.number,
                            issue.title if issue else "", "failed", f"异常: {e}")
            _log(log_dir, f"{p.repo.name}#{p.item.number} 修复异常:\n{traceback.format_exc()}")
        rows.append(row)
        _log(log_dir, f"{p.repo.name}#{p.item.number} -> {row.status}")

    stats = {
        "repos": len(repos),
        "issues": total_open,
        "fixed": sum(1 for r in rows if r.status == "fixed"),
        "would_fix": sum(1 for r in rows if r.status == "would_fix"),
        "skipped": sum(1 for r in rows if r.status == "skipped"),
        "failed": sum(1 for r in rows if r.status == "failed"),
        "deferred": sum(1 for r in rows if r.status == "deferred"),
    }
    html = build_html(stats, rows)
    prefix = "[auto-pr][DRY-RUN] " if dry_run else "[auto-pr] "
    action = f"将修复 {stats['would_fix']}" if dry_run else f"修复 {stats['fixed']}"
    subject = (f"{prefix}{datetime.date.today().isoformat()} "
               f"{action} / 跳过 {stats['skipped']} / 失败 {stats['failed']}")
    send_email(cfg, subject, html)
    _log(log_dir, f"完成: {stats}")
```

`run.py`:
```python
#!/usr/bin/env python3
import sys
from auto_pr.orchestrator import run

if __name__ == "__main__":
    dry_run = "--dry-run" in sys.argv[1:]
    run(dry_run=dry_run)
```

- [ ] **Step 4: 运行全部测试,确认通过**

Run: `cd /home/tong/code/auto-pr && python -m pytest -q`
Expected: PASS(所有测试通过)。

- [ ] **Step 5: Commit**

```bash
git add auto_pr/orchestrator.py auto_pr/fix.py run.py tests/test_orchestrator.py
git commit -m "feat: add orchestrator tying full pipeline together"
```

---

## Task 11: cron 薄壳、README 与首次试跑

**Files:**
- Create: `cron_wrapper.sh`, `README.md`

- [ ] **Step 1: 写 cron_wrapper.sh**

`cron_wrapper.sh`:
```bash
#!/usr/bin/env bash
# cron 最小环境通常缺 nvm 的 PATH。这里显式补上 node/claude/gh 的路径再运行。
set -euo pipefail

# nvm 安装的 node(按需调整版本路径)
export PATH="$HOME/.nvm/versions/node/v24.15.0/bin:/usr/local/bin:/usr/bin:/bin:$PATH"

REPO_DIR="$HOME/code/auto-pr"
LOG_DIR="$REPO_DIR/logs"
mkdir -p "$LOG_DIR"

cd "$REPO_DIR"
python3 run.py >> "$LOG_DIR/cron-$(date +%F).log" 2>&1
```

设可执行:`chmod +x cron_wrapper.sh`

- [ ] **Step 2: 写 README.md**

`README.md`(关键内容):
```markdown
# auto-pr

每天 16:00 自动遍历 ~/code 下的 GitHub 仓库,用 Claude 挑选清晰的 issue 修复、测试并开 PR,最后发邮件汇总。

## 前置条件
- `gh` CLI 已认证(`gh auth status`)
- `claude` CLI 已安装
- Python 3.11+(用到 tomllib)
- `pip install -r requirements.txt`(仅测试需要 pytest)

## 配置
1. `cp config.example.toml config.toml`
2. 填写 SMTP(Gmail 需用 app password)与收件人
3. `chmod 600 config.toml`

## 首次手动试跑(先 dry-run!)
先用 dry-run:照常发现仓库、拉 issue、跑分类,但**不改代码、不 push、不提 PR、不打标签**,只把"本会修哪些 / 跳过哪些"汇总成邮件给你确认。
```bash
cd ~/code/auto-pr
python3 run.py --dry-run
```
确认分类靠谱后,再真正跑(会真的提 PR):
```bash
python3 run.py
```
检查收到的邮件与 logs/ 下日志。

## 安装 cron(每天 16:00)
```bash
chmod +x cron_wrapper.sh
( crontab -l 2>/dev/null; echo "0 16 * * * $HOME/code/auto-pr/cron_wrapper.sh" ) | crontab -
```
确认:`crontab -l`

## 安全说明
- 代码改动只在 ~/code/auto-pr/work/ 的隔离 git worktree 中进行,不触碰原始工作目录。
- 处理过的 issue 打 `auto-pr-tried` 标签去重。
- 每仓库最多 3 个、全局最多 9 个 issue/次,轮转分配。
```

- [ ] **Step 3: 校验 cron_wrapper.sh 语法**

Run: `bash -n /home/tong/code/auto-pr/cron_wrapper.sh && echo OK`
Expected: `OK`。

- [ ] **Step 4: 全量测试 + 提交**

Run: `cd /home/tong/code/auto-pr && python -m pytest -q`
Expected: 全部 PASS。

```bash
chmod +x cron_wrapper.sh run.py
git add cron_wrapper.sh README.md
git commit -m "docs: add cron wrapper and README"
```

- [ ] **Step 5: 真实试跑(需用户先填 config.toml)**

> 这一步需要真实凭据,由用户在填好 `config.toml` 后手动执行。**务必先 dry-run**:
> ```bash
> cd ~/code/auto-pr && python3 run.py --dry-run   # 不提 PR,只发"将修复哪些"的汇总邮件
> ```
> 确认分类靠谱后再真正跑:
> ```bash
> cd ~/code/auto-pr && python3 run.py
> ```
> 验证:收到汇总邮件;`logs/` 有当日日志;GitHub 上对应仓库出现 `auto-pr/issue-*` 分支与正式 PR;被处理 issue 带 `auto-pr-tried` 标签。确认无误后再用 Task 11 Step 2 的命令安装 crontab。

---

## Self-Review

**Spec coverage:**
- 遍历 ~/code 子目录、筛 GitHub 仓库 → Task 4 ✅
- 拉 issue → Task 5 `list_open_issues` ✅
- 分类(清晰/跳过 + needs_clarification)→ Task 6 ✅
- 每仓库 ≤3、全局 ≤9、轮转分配 → Task 7 ✅
- 技术顺序 + 依赖/堆叠 PR → Task 6(order/depends_on)+ Task 8(base 分支)✅
- 隔离 worktree、不碰工作目录 → Task 8 ✅
- 修复 + 测试 + 正式 PR + Closes #N → Task 8 ✅
- 去重(标签 + 已有 PR)→ Task 5/8 + Task 10 过滤 ✅
- 邮件 HTML 表格(已修/跳过/失败/未处理)→ Task 9 + Task 10 ✅
- SMTP 发送 → Task 9(smtplib,替代 msmtp)✅
- 配置文件 + gitignore → Task 3 + 已有 .gitignore ✅
- 错误隔离 + 日志 → Task 10 ✅
- cron 16:00 → Task 11 ✅
- dry-run 安全试跑(不提 PR,仅汇总将修复哪些)→ Task 10(`dry_run` 参数 + would_fix 状态)+ Task 9(状态标签/总览)+ run.py `--dry-run` ✅
- 自身测试 → 各 Task 单测 ✅

**Placeholder scan:** 无 TODO/TBD;每个代码步骤含完整代码。Task 8 用 `item.reason` 占位已在 Task 10 Step 3a 明确补成真实 title/body,并说明原因。

**Type consistency:** `fix_issue(repo, item, work_root, branch_of, timeout, issue=None)` 在 Task 8/10 一致;`Classification.fixable/skipped`、`ResultRow(status in fixed/skipped/failed/deferred)`、`allocate(classifications, repos, max_per_repo, max_total)`、`TRIED_LABEL="auto-pr-tried"` 全程一致。`build_html(stats, rows)`/`send_email(config, subject, html)` 签名一致。
