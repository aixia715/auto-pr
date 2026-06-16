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
