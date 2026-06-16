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
    def _create_pr(owner_repo, head, base, title, body):
        created.setdefault("pr", (head, base))
        return "https://github.com/x/y/pull/1"
    monkeypatch.setattr(fix.github, "create_pr", _create_pr)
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
