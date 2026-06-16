from auto_pr.planning import allocate
from auto_pr.models import Repo, FixableItem, SkippedItem, Classification


def _repo(name):
    return Repo(name, f"/x/{name}", f"o/{name}", "main")


def _cls(numbers):
    fx = [FixableItem(number=n, order=i + 1, depends_on=None, reason="")
          for i, n in enumerate(numbers)]
    return Classification(fixable=fx, skipped=[])


def test_round_robin_distribution():
    repos = [_repo("a"), _repo("b"), _repo("c")]
    classifications = {
        "a": _cls([1, 2, 3, 4]),   # 4 个,但每仓库上限 3
        "b": _cls([10, 11]),
        "c": _cls([20, 21, 22, 23]),
    }
    planned = allocate(classifications, repos, max_per_repo=3, max_total=9)
    # 轮转顺序:a1,b10,c20, a2,b11,c21, a3,(b 用完),c22  -> 共 8 个(b 只有2)
    seq = [(p.repo.name, p.item.number) for p in planned]
    assert seq == [
        ("a", 1), ("b", 10), ("c", 20),
        ("a", 2), ("b", 11), ("c", 21),
        ("a", 3), ("c", 22),
    ]
    # a 被截到 3 个(不含 4),c 被 max_total 截到 3 个(不含 23)
    assert ("a", 4) not in seq
    assert ("c", 23) not in seq


def test_max_total_caps():
    repos = [_repo("a"), _repo("b"), _repo("c"), _repo("d")]
    classifications = {r.name: _cls([1, 2, 3]) for r in repos}  # 4*3=12 可选
    planned = allocate(classifications, repos, max_per_repo=3, max_total=9)
    assert len(planned) == 9


def test_repo_order_preserved_within_repo():
    repos = [_repo("a")]
    classifications = {"a": _cls([5, 6, 7])}
    planned = allocate(classifications, repos, max_per_repo=3, max_total=9)
    assert [p.item.number for p in planned] == [5, 6, 7]
