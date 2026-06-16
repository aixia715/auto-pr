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
