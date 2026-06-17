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
    telegram_bot_token: str = ""
    telegram_chat_id: str = ""

    @property
    def email_enabled(self) -> bool:
        return all([self.smtp_host, self.smtp_user, self.smtp_password, self.to])

    @property
    def telegram_enabled(self) -> bool:
        return bool(self.telegram_bot_token and self.telegram_chat_id)


def load_config(path: str) -> Config:
    with open(path, "rb") as f:
        data = tomllib.load(f)

    smtp = data.get("smtp", {})
    run = data.get("run", {})
    telegram = data.get("telegram", {})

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
        telegram_bot_token=telegram.get("bot_token", ""),
        telegram_chat_id=telegram.get("chat_id", ""),
    )

    if not (cfg.email_enabled or cfg.telegram_enabled):
        raise ValueError("至少需要配置一个通知渠道(SMTP 或 Telegram)")
    return cfg
