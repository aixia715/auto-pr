from auto_pr.telegram_report import build_rich_message
from auto_pr.models import ResultRow


def _blocks(payload):
    return payload["blocks"]


def test_build_rich_message_structure_and_content():
    rows = [
        ResultRow("reflow", 12, "Fix crash", "fixed", "done", "http://pr/1"),
        ResultRow("reflow", 7, "Vague", "skipped", "需明确:指哪个指标", None),
        ResultRow("speed", 3, "Bug", "failed", "测试未通过", None),
    ]
    stats = {"repos": 2, "issues": 3, "fixed": 1, "would_fix": 0,
             "skipped": 1, "failed": 1, "deferred": 0}
    payload = build_rich_message(stats, rows)
    blocks = _blocks(payload)
    types = [b["type"] for b in blocks]
    assert types == ["section_heading", "paragraph", "table"]

    heading = blocks[0]["text"]
    assert "auto-pr 每日汇总" in heading
    assert not heading.startswith("[DRY-RUN]")

    overview = blocks[1]["text"]
    assert "扫描 2" in overview
    assert "修复 1" in overview
    assert "失败 1" in overview

    table = blocks[2]
    assert table["header"] == ["仓库", "Issue", "状态", "备注"]
    cells = [[c.get("text") for c in r] for r in table["rows"]]
    assert cells[0][0] == "reflow" and cells[0][1] == "#12 Fix crash"
    assert "已修并提 PR" in cells[0][2]
    assert cells[2][0] == "speed"
    note_cell = table["rows"][0][3]
    assert note_cell["url"] == "http://pr/1"
    assert table["rows"][1][3].get("url") is None
    assert table["rows"][1][3]["text"] == "需明确:指哪个指标"


def test_build_rich_message_dry_run_marks_heading():
    stats = {"repos": 1, "issues": 1, "fixed": 0, "would_fix": 1,
             "skipped": 0, "failed": 0, "deferred": 0}
    rows = [ResultRow("reflow", 12, "Fix crash", "would_fix", "理由:clear", None)]
    payload = build_rich_message(stats, rows, dry_run=True)
    blocks = payload["blocks"]
    assert blocks[0]["text"].startswith("[DRY-RUN]")
    assert "将修复(dry-run) 1" in blocks[1]["text"]
    assert "将会修复" in blocks[2]["rows"][0][2]["text"]
