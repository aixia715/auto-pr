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
