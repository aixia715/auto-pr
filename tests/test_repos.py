import auto_pr.repos as repos
from auto_pr.repos import parse_github_remote, discover_repos, _default_branch


class _R:
    def __init__(self, returncode=0, stdout="", stderr=""):
        self.returncode = returncode
        self.stdout = stdout
        self.stderr = stderr


def test_default_branch_from_local_origin_head(monkeypatch):
    # 本地已设置 origin/HEAD 时,直接用它
    def fake_run(cmd, cwd=None, timeout=None, check=False):
        if cmd[3:4] == ["symbolic-ref"]:
            return _R(returncode=0, stdout="refs/remotes/origin/main\n")
        raise AssertionError(f"不该再调用其它命令: {cmd}")

    monkeypatch.setattr(repos.shell, "run", fake_run)
    assert _default_branch("/x") == "main"


def test_default_branch_falls_back_to_remote_not_hardcoded_main(monkeypatch):
    # 复现 bug:origin/HEAD 未设置时,应问远端真实默认分支(master),
    # 而不是写死返回 main。
    def fake_run(cmd, cwd=None, timeout=None, check=False):
        if cmd[3:4] == ["symbolic-ref"]:
            return _R(returncode=128, stderr="not a symbolic ref")
        if cmd[3:5] == ["ls-remote", "--symref"]:
            return _R(returncode=0,
                      stdout="ref: refs/heads/master\tHEAD\nc8b2ded\tHEAD\n")
        raise AssertionError(f"未预期的命令: {cmd}")

    monkeypatch.setattr(repos.shell, "run", fake_run)
    assert _default_branch("/x") == "master"


def test_default_branch_final_fallback(monkeypatch):
    # 两条都拿不到时,最后才回退 main
    def fake_run(cmd, cwd=None, timeout=None, check=False):
        return _R(returncode=128, stderr="boom")

    monkeypatch.setattr(repos.shell, "run", fake_run)
    assert _default_branch("/x") == "main"


def test_parse_github_remote_https():
    assert parse_github_remote("https://github.com/aixia715/reflow.git") == "aixia715/reflow"


def test_parse_github_remote_ssh():
    assert parse_github_remote("git@github.com:aixia715/speed.git") == "aixia715/speed"


def test_parse_github_remote_non_github():
    assert parse_github_remote("https://gitlab.com/foo/bar.git") is None
    assert parse_github_remote("") is None


def test_discover_repos_filters_non_github(tmp_path, monkeypatch):
    # 造 3 个子目录
    (tmp_path / "ghrepo").mkdir()
    (tmp_path / "gitlabrepo").mkdir()
    (tmp_path / "plaindir").mkdir()

    def fake_run(cmd, cwd=None, timeout=None, check=False):
        class R:
            returncode = 0
            stdout = ""
            stderr = ""
        r = R()
        path = cmd[2] if cmd[:2] == ["git", "-C"] else ""
        sub = cmd[3:] if len(cmd) > 3 else []
        if sub[:2] == ["rev-parse", "--is-inside-work-tree"]:
            r.returncode = 0 if "plaindir" not in path else 1
            r.stdout = "true" if "plaindir" not in path else ""
        elif sub[:2] == ["remote", "get-url"]:
            if "ghrepo" in path:
                r.stdout = "https://github.com/aixia715/ghrepo.git"
            else:
                r.stdout = "https://gitlab.com/x/gitlabrepo.git"
        elif sub[:1] == ["symbolic-ref"]:
            r.stdout = "refs/remotes/origin/main"
        return r

    monkeypatch.setattr(repos.shell, "run", fake_run)
    found = discover_repos(str(tmp_path))
    names = [r.name for r in found]
    assert names == ["ghrepo"]
    assert found[0].owner_repo == "aixia715/ghrepo"
    assert found[0].default_branch == "main"
