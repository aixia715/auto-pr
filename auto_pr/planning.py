from auto_pr.models import Repo, Classification, PlannedItem


def allocate(classifications: dict[str, Classification],
             repos: list[Repo],
             max_per_repo: int,
             max_total: int) -> list[PlannedItem]:
    """轮转分配:每轮从每个仓库取下一个 fixable(按 order),直到 max_total
    或所有仓库都已取满 max_per_repo / 取空。保持仓库内 order 顺序。"""
    # 每个仓库已排序的 fixable(parse_classification 已按 order 排序)
    queues = {r.name: list(classifications.get(r.name).fixable
                           if classifications.get(r.name) else [])
              for r in repos}
    taken = {r.name: 0 for r in repos}
    planned: list[PlannedItem] = []
    repo_by_name = {r.name: r for r in repos}

    max_rounds = max_per_repo
    for round_idx in range(max_rounds):
        for r in repos:
            if len(planned) >= max_total:
                return planned
            q = queues[r.name]
            if round_idx < len(q) and taken[r.name] < max_per_repo:
                planned.append(PlannedItem(repo=repo_by_name[r.name],
                                           item=q[round_idx]))
                taken[r.name] += 1
    return planned
