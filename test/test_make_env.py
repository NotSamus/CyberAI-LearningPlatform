"""deploy/scripts/make-env.sh: it makes the secrets once and keeps them, and with --ip sets the addresses
for a server without a domain name (docker-compose.ip.yml)."""
import shutil
import subprocess
from pathlib import Path

DEPLOY = Path(__file__).resolve().parents[1] / "deploy"


def make_env(folder: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["bash", str(DEPLOY / "scripts/make-env.sh"), *args, str(folder)], capture_output=True, text=True)


def settings(folder: Path) -> dict[str, str]:
    lines = (folder / ".env").read_text().splitlines()
    return dict(line.split("=", 1) for line in lines if "=" in line and not line.startswith("#"))


def test_ip_sets_the_addresses_and_keeps_the_secrets(tmp_path):
    shutil.copy(DEPLOY / ".env.example", tmp_path / ".env.example")
    assert make_env(tmp_path).returncode == 0
    first = settings(tmp_path)
    assert len(first["POSTGRES_PASSWORD"]) == 64 and first["APP_ORIGIN"] == "https://app.school.example"

    result = make_env(tmp_path, "--ip=10.0.0.5")
    assert result.returncode == 0, result.stderr
    second = settings(tmp_path)
    assert second["POSTGRES_PASSWORD"] == first["POSTGRES_PASSWORD"]      # never a new one on a running server
    assert (second["APP_DOMAIN"], second["HUB_DOMAIN"]) == ("10.0.0.5", "10.0.0.5:8081")
    assert (second["APP_ORIGIN"], second["HUB_ORIGIN"]) == ("http://10.0.0.5", "http://10.0.0.5:8081")
    assert second["COMPOSE_FILE"] == "docker-compose.yml:docker-compose.ip.yml"

    make_env(tmp_path, "--ip=10.0.0.6")                                  # the address changed: replaced, not added twice
    text = (tmp_path / ".env").read_text()
    assert text.count("\nAPP_DOMAIN=") == 1 and text.count("\nCOMPOSE_FILE=") == 1 and "APP_DOMAIN=10.0.0.6" in text


def test_ip_refuses_what_is_not_an_address(tmp_path):
    shutil.copy(DEPLOY / ".env.example", tmp_path / ".env.example")
    result = make_env(tmp_path, "--ip=10.0.0.5; rm -rf /")
    assert result.returncode == 1 and "Give it: --ip=" in result.stderr
    assert not (tmp_path / ".env").exists()
