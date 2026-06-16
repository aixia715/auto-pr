from auto_pr.shell import run


def test_run_captures_stdout():
    result = run(["echo", "hello"])
    assert result.returncode == 0
    assert result.stdout.strip() == "hello"


def test_run_nonzero_does_not_raise_by_default():
    result = run(["bash", "-c", "exit 3"])
    assert result.returncode == 3
