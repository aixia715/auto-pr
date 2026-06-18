import os
import datetime
import traceback
from auto_pr.config import load_config
from auto_pr.repos import discover_repos
from auto_pr import github
from auto_pr.classify import classify
from auto_pr.planning import allocate
from auto_pr.fix import fix_issue
from auto_pr.email_report import build_html, send_email
from auto_pr.telegram_report import send_telegram
from auto_pr.github import TRIED_LABEL
from auto_pr.models import ResultRow

DEFAULT_CONFIG = os.path.join(os.path.dirname(os.path.dirname(__file__)), "config.toml")
DEFAULT_WORK = os.path.join(os.path.dirname(os.path.dirname(__file__)), "work")
DEFAULT_LOGS = os.path.join(os.path.dirname(os.path.dirname(__file__)), "logs")


def _log(log_dir, msg):
    os.makedirs(log_dir, exist_ok=True)
    stamp = datetime.datetime.now().isoformat(timespec="seconds")
    line = f"[{stamp}] {msg}\n"
    with open(os.path.join(log_dir, datetime.date.today().isoformat() + ".log"), "a") as f:
        f.write(line)


def run(config_path: str = DEFAULT_CONFIG, work_root: str = DEFAULT_WORK,
        log_dir: str = DEFAULT_LOGS, dry_run: bool = False) -> None:
    cfg = load_config(config_path)
    repos = discover_repos(cfg.scan_root)
    _log(log_dir, f"发现 {len(repos)} 个 GitHub 仓库" + ("(dry-run)" if dry_run else ""))

    rows: list[ResultRow] = []
    classifications = {}
    issue_lookup = {}           # (repo_name, number) -> Issue
    total_open = 0

    for repo in repos:
        try:
            issues = github.list_open_issues(repo.owner_repo)
        except Exception as e:  # noqa: BLE001
            _log(log_dir, f"{repo.name} 列 issue 失败: {e}")
            continue
        total_open += len(issues)
        candidates = []
        for it in issues:
            issue_lookup[(repo.name, it.number)] = it
            if TRIED_LABEL in it.labels:
                continue
            if github.find_open_pr_for_issue(repo.owner_repo, it.number):
                continue
            candidates.append(it)
        if not candidates:
            classifications[repo.name] = None
            continue
        try:
            classifications[repo.name] = classify(repo, candidates, model=cfg.claude_model)
        except Exception as e:  # noqa: BLE001
            classifications[repo.name] = None
            rows.append(ResultRow(repo.name, 0, "(分类失败)", "failed", str(e)))
            _log(log_dir, f"{repo.name} 分类失败: {e}")

    # 跳过项进表
    for repo in repos:
        cls = classifications.get(repo.name)
        if not cls:
            continue
        for sk in cls.skipped:
            it = issue_lookup.get((repo.name, sk.number))
            title = it.title if it else ""
            note = f"需明确:{sk.needs_clarification}" if sk.needs_clarification else sk.reason
            rows.append(ResultRow(repo.name, sk.number, title, "skipped", note))

    planned = allocate(classifications, repos, cfg.max_per_repo, cfg.max_total)
    planned_keys = {(p.repo.name, p.item.number) for p in planned}

    # 超额未处理的 fixable -> deferred
    for repo in repos:
        cls = classifications.get(repo.name)
        if not cls:
            continue
        for fx in cls.fixable:
            if (repo.name, fx.number) not in planned_keys:
                it = issue_lookup.get((repo.name, fx.number))
                rows.append(ResultRow(repo.name, fx.number, it.title if it else "",
                                      "deferred", "本次名额已满,下次优先"))

    branch_of: dict[int, str] = {}
    for p in planned:
        issue = issue_lookup.get((p.repo.name, p.item.number))
        if dry_run:
            # dry-run:不改代码、不 push、不提 PR、不打标签,只记录"本会修复"。
            row = ResultRow(p.repo.name, p.item.number,
                            issue.title if issue else "", "would_fix",
                            f"理由:{p.item.reason}")
            rows.append(row)
            _log(log_dir, f"{p.repo.name}#{p.item.number} -> would_fix (dry-run)")
            continue
        try:
            row = fix_issue(p.repo, p.item, work_root, branch_of,
                            cfg.fix_timeout_seconds, issue=issue)
        except Exception as e:  # noqa: BLE001
            row = ResultRow(p.repo.name, p.item.number,
                            issue.title if issue else "", "failed", f"异常: {e}")
            _log(log_dir, f"{p.repo.name}#{p.item.number} 修复异常:\n{traceback.format_exc()}")
        rows.append(row)
        detail = f": {row.note}" if row.status == "failed" and row.note else ""
        _log(log_dir, f"{p.repo.name}#{p.item.number} -> {row.status}{detail}")

    stats = {
        "repos": len(repos),
        "issues": total_open,
        "fixed": sum(1 for r in rows if r.status == "fixed"),
        "would_fix": sum(1 for r in rows if r.status == "would_fix"),
        "skipped": sum(1 for r in rows if r.status == "skipped"),
        "failed": sum(1 for r in rows if r.status == "failed"),
        "deferred": sum(1 for r in rows if r.status == "deferred"),
    }
    prefix = "[auto-pr][DRY-RUN] " if dry_run else "[auto-pr] "
    action = f"将修复 {stats['would_fix']}" if dry_run else f"修复 {stats['fixed']}"
    subject = (f"{prefix}{datetime.date.today().isoformat()} "
               f"{action} / 跳过 {stats['skipped']} / 失败 {stats['failed']}")

    if cfg.email_enabled:
        try:
            send_email(cfg, subject, build_html(stats, rows))
        except Exception as e:  # noqa: BLE001 — 单渠道失败不应中断整体
            _log(log_dir, f"邮件发送失败: {e}")
    if cfg.telegram_enabled:
        try:
            send_telegram(cfg, stats, rows, dry_run=dry_run)
        except Exception as e:  # noqa: BLE001
            _log(log_dir, f"Telegram 发送失败: {e}")
    _log(log_dir, f"完成: {stats}")
