import auto_pr.repos as repos
from auto_pr.repos import parse_github_remote, discover_repos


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
