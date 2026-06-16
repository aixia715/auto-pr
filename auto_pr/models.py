from dataclasses import dataclass, field


@dataclass
class Repo:
    name: str
    path: str
    owner_repo: str          # "owner/repo"
    default_branch: str


@dataclass
class Issue:
    number: int
    title: str
    body: str
    labels: list[str] = field(default_factory=list)


@dataclass
class FixableItem:
    number: int
    order: int               # 仓库内技术执行顺序(1 起)
    depends_on: int | None   # 依赖的同仓库 issue 编号,无则 None
    reason: str


@dataclass
class SkippedItem:
    number: int
    reason: str
    needs_clarification: str


@dataclass
class Classification:
    fixable: list[FixableItem]
    skipped: list[SkippedItem]


@dataclass
class PlannedItem:
    repo: Repo
    item: FixableItem


@dataclass
class ResultRow:
    repo: str
    number: int
    title: str
    status: str              # "fixed" | "skipped" | "failed" | "deferred"
    note: str
    pr_url: str | None = None
