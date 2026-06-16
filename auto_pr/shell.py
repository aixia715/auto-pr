import subprocess


def run(cmd, cwd=None, timeout=None, check=False):
    """统一的子进程封装。返回 CompletedProcess(text 模式,捕获 stdout/stderr)。

    所有外部命令(git/gh/claude)都经此调用,测试时 monkeypatch 本函数即可隔离副作用。
    """
    return subprocess.run(
        cmd,
        cwd=cwd,
        timeout=timeout,
        check=check,
        capture_output=True,
        text=True,
    )
