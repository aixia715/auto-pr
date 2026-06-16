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


def load_config(path: str) -> Config:
    with open(path, "rb") as f:
        data = tomllib.load(f)

    smtp = data.get("smtp", {})
    run = data.get("run", {})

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
    )

    required = {
        "smtp.host": cfg.smtp_host,
        "smtp.user": cfg.smtp_user,
        "smtp.password": cfg.smtp_password,
        "smtp.to": cfg.to,
    }
    missing = [k for k, v in required.items() if not v]
    if missing:
        raise ValueError(f"config 缺少必填字段: {', '.join(missing)}")
    return cfg
