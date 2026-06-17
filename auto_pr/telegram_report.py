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
