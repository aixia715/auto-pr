import auto_pr.orchestrator as orch
from auto_pr.models import (
    Repo, Issue, FixableItem, SkippedItem, Classification, PlannedItem, ResultRow,
)


def test_run_end_to_end_with_stubs(monkeypatch, tmp_path):
    cfg = type("C", (), {})()
    cfg.scan_root = "/code"; cfg.max_per_repo = 3; cfg.max_total = 9
    cfg.fix_timeout_seconds = 60; cfg.claude_model = None
    cfg.smtp_host = "h"; cfg.to = "t"
    cfg.email_enabled = True; cfg.telegram_enabled = False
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
    cfg.email_enabled = True; cfg.telegram_enabled = False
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
    orch.run("dummy", work_root=str(tmp_path), log_dir=str(tmp_path))
    assert calls["email"] == 0
    assert calls["telegram"] == 1
