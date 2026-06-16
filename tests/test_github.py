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


def test_find_open_pr_no_false_match_on_longer_number(monkeypatch):
    # PR closes #120, must NOT be treated as a PR for issue #12
    payload = json.dumps([{"url": "https://github.com/x/y/pull/9",
                           "body": "Closes #120"}])
    monkeypatch.setattr(gh.shell, "run",
                        _fake_run_factory([("pr list", 0, payload)]))
    assert gh.find_open_pr_for_issue("x/y", 12) is None


def test_find_open_pr_matches_exact_number_with_boundary(monkeypatch):
    payload = json.dumps([{"url": "https://github.com/x/y/pull/9",
                           "body": "Closes #12."}])
    monkeypatch.setattr(gh.shell, "run",
                        _fake_run_factory([("pr list", 0, payload)]))
    assert gh.find_open_pr_for_issue("x/y", 12) == "https://github.com/x/y/pull/9"
