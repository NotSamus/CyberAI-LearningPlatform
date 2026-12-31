"""./cyberai.sh, the server console: it refuses a server name ssh would read as an option, keeps
what it was told, and its dependency check runs (here, on this computer)."""
import os
import subprocess
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "cyberai.sh"


def menu(tmp_path, keys: str):
    env = {**os.environ, "CYBERAI_CONFIG": str(tmp_path / "server"), "NO_COLOR": "1"}
    return subprocess.run([str(SCRIPT)], input=keys, env=env, capture_output=True, text=True, timeout=60)


def test_a_server_name_that_ssh_would_read_as_an_option_is_refused(tmp_path):
    result = menu(tmp_path, "-oProxyCommand=touch\n")
    assert result.returncode == 1 and "Not a server name" in result.stdout
    assert not (tmp_path / "server").exists()


def test_it_keeps_the_server_and_checks_it(tmp_path):
    result = menu(tmp_path, "local\n\n\n2\n\nq\n")
    assert result.returncode == 0, result.stderr
    assert "SERVER=local\n" in (tmp_path / "server").read_text()
    assert "C Y B E R" in result.stdout and "Checking local" in result.stdout and "folder" in result.stdout
