import datetime
import json
import urllib.request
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


def build_rich_message(stats: dict, rows: list[ResultRow], dry_run: bool = False) -> dict:
    """构造 sendRichMessage 的富内容 payload(基本块:标题/段落/表格)。

    返回结构是本项目自洽的内部表示;sendRichMessage 的确切字段名以真实 API 验证为准,
    一切富消息结构都集中在本函数,变动只需改这里。"""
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

    table_rows = []
    for repo in sorted(by_repo):
        for r in by_repo[repo]:
            label = _STATUS_LABEL.get(r.status, r.status)
            if r.pr_url:
                note_cell = {"text": r.pr_url, "url": r.pr_url}
            else:
                note_cell = {"text": r.note or ""}
            table_rows.append([
                {"text": r.repo},
                {"text": f"#{r.number} {r.title}"},
                {"text": label},
                note_cell,
            ])

    return {
        "blocks": [
            {"type": "section_heading", "text": title},
            {"type": "paragraph", "text": overview},
            {"type": "table", "header": ["仓库", "Issue", "状态", "备注"], "rows": table_rows},
        ]
    }


_API_URL = "https://api.telegram.org/bot{token}/sendRichMessage"


def _post(url: str, payload_bytes: bytes, timeout: int = 30) -> dict:
    req = urllib.request.Request(
        url, data=payload_bytes,
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode())


def send_telegram(config: Config, stats: dict, rows: list[ResultRow],
                  dry_run: bool = False) -> None:
    content = build_rich_message(stats, rows, dry_run)
    body = {"chat_id": config.telegram_chat_id, "content": content}
    url = _API_URL.format(token=config.telegram_bot_token)
    result = _post(url, json.dumps(body).encode("utf-8"))
    if not result.get("ok"):
        raise RuntimeError(f"Telegram 发送失败: {result.get('description')}")
