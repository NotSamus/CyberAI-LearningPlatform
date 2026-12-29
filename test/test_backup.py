"""./backup.sh, on a Postgres and a notebook home made for this test only: what it saves comes back, a
failed backup deletes nothing, and only backups older than 30 days go. Skipped without Docker."""
import os
import subprocess
import time
import uuid
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "backup.sh"
COMPOSE = """
name: {project}
services:
  db:
    image: postgres:16
    environment: {{POSTGRES_USER: platform, POSTGRES_PASSWORD: test-only-password, POSTGRES_DB: platform}}
    volumes: [pg-data:/var/lib/postgresql/data]
  site:                 # stands in for the hub: restoring is refused while it runs
    image: postgres:16
    entrypoint: [sleep, "600"]
    init: true
volumes:
  pg-data:
"""


def run(*command, env=None, stdin="", ok=True):
    result = subprocess.run(command, env={**os.environ, **(env or {})}, input=stdin, capture_output=True, text=True)
    if ok:
        assert result.returncode == 0, result.stdout + result.stderr
    return result


class Platform:
    """A throwaway platform: its own compose project, home volume and backup folder."""

    def __init__(self, folder: Path):
        self.project = f"cyberai-backup-test-{uuid.uuid4().hex[:8]}"
        self.file = folder / "compose.yml"
        self.file.write_text(COMPOSE.format(project=self.project))
        self.home = f"{self.project}-home-s-2d1"
        self.backups = folder / "backups"
        self.env = {"COMPOSE_FILE": str(self.file), "BACKUP_DIR": str(self.backups), "HOMES": f"{self.project}-home-"}

    def backup(self, *args, **kwargs):
        return run(str(SCRIPT), *args, env=self.env, **kwargs)

    def compose(self, *args):
        return run("docker", "compose", "-f", str(self.file), *args).stdout

    def sql(self, statement):
        return self.compose("exec", "-T", "db", "psql", "-U", "platform", "-v", "ON_ERROR_STOP=1", "-qtAc", statement).strip()

    def in_home(self, command):
        return run("docker", "run", "--rm", "--network", "none", "-v", f"{self.home}:/h", "-w", "/h",
                   "--entrypoint", "sh", "postgres:16", "-c", command).stdout.strip()

    def names(self):
        return sorted(p.name for p in self.backups.iterdir() if p.is_dir())


@pytest.fixture
def platform(tmp_path):
    if subprocess.run(["docker", "info"], capture_output=True).returncode:
        pytest.skip("Docker is not running")
    platform = Platform(tmp_path)
    try:
        yield platform
    finally:
        platform.compose("down", "-v", "--timeout", "1")
        run("docker", "volume", "rm", "-f", platform.home)


def test_backup_and_restore(platform):
    # An empty database is not a backup (and Postgres is started for it, then stopped again).
    refused = platform.backup(ok=False)
    assert refused.returncode == 1 and "nothing to back up" in refused.stderr
    assert platform.names() == []
    assert platform.compose("ps", "--services", "--status", "running").strip() == ""

    platform.compose("up", "-d", "--wait", "db")
    platform.sql("CREATE TABLE users (name text); INSERT INTO users VALUES ('maria')")
    platform.in_home("mkdir .local && echo big > .local/package && echo first > lab.ipynb && chown -R 1000:100 .")

    # Deletion: a folder past 30 days goes, a younger one and anything that is not a backup stay.
    old, young, other = (platform.backups / n for n in ("2026-01-01_23-00-01", "2026-01-03_23-00-01", "2026-photos"))
    for folder, days in ((old, 30.1), (young, 29.9), (other, 400)):
        folder.mkdir()
        os.utime(folder, (time.time() - days * 86400,) * 2)
    failed = run(str(SCRIPT), env={**platform.env, "PATH": f"{broken_tar(platform)}:{os.environ['PATH']}"}, ok=False)
    assert failed.returncode != 0
    assert old.exists()                                       # a night that fails deletes nothing...
    assert len(platform.names()) == 3                         # ...and leaves nothing half done
    platform.backup()
    assert not old.exists() and young.exists() and other.exists()
    (saved,) = set(platform.names()) - {young.name, other.name}
    assert (platform.backups / saved).stat().st_mode & 0o077 == 0
    young.rmdir()

    # The platform changes: a row goes, a newer version adds a table, a notebook is ruined, another is made.
    platform.sql("DELETE FROM users; CREATE TABLE from_a_newer_version (id int)")
    platform.in_home("echo ruined > lab.ipynb && echo new > other.ipynb")

    platform.compose("up", "-d", "site")
    running = platform.backup("restore", stdin="yes\n", ok=False)
    assert running.returncode == 1 and "the site is running" in running.stderr
    platform.compose("stop", "--timeout", "1", "site")
    assert platform.backup("restore", stdin="no\n", ok=False).returncode == 1
    assert platform.sql("SELECT count(*) FROM users") == "0"

    platform.backup("restore", saved[:10], stdin="yes\n")     # by its day
    assert platform.sql("SELECT name FROM users") == "maria"
    assert platform.sql("SELECT to_regclass('from_a_newer_version')") == ""
    assert platform.in_home("cat lab.ipynb other.ipynb; stat -c %u:%g lab.ipynb; cat .local/package") == "first\nnew\n1000:100\nbig"

    # The state before the restore was saved: restoring that one by its full name undoes the restore.
    before = next(n for n in platform.names() if n.endswith("-before-restore"))
    platform.backup("restore", before, stdin="yes\n")
    assert platform.sql("SELECT count(*) FROM users") == "0"
    assert platform.in_home("cat lab.ipynb") == "ruined"

    # A damaged backup changes nothing.
    dump = platform.backups / saved / "database.dump"
    content = dump.read_bytes()
    dump.write_bytes(content[: len(content) // 2])
    damaged = platform.backup("restore", saved, stdin="yes\n", ok=False)
    assert damaged.returncode == 1 and "Nothing was changed" in damaged.stderr
    assert platform.sql("SELECT count(*) FROM users") == "0"
    dump.write_bytes(content)

    # A new server: no database, no homes. The newest backup is never a "-before-restore" one.
    platform.compose("down", "-v", "--timeout", "1")
    run("docker", "volume", "rm", platform.home)
    platform.backup("restore", stdin="yes\n")
    platform.compose("up", "-d", "--wait", "db")
    assert platform.sql("SELECT name FROM users") == "maria"
    assert platform.in_home("cat lab.ipynb; stat -c %u:%g . lab.ipynb; ls -A") == "first\n1000:100\n1000:100\nlab.ipynb"   # no .local


def broken_tar(platform) -> Path:
    """A folder with a `docker` that fails on `docker run`, as when a home cannot be read."""
    folder = platform.file.parent / "bin"
    folder.mkdir()
    real = run("which", "docker").stdout.strip()
    (folder / "docker").write_text(f'#!/bin/sh\n[ "$1" != run ] || exit 2\nexec {real} "$@"\n')
    (folder / "docker").chmod(0o755)
    return folder


def test_schedule_keeps_the_rest_of_the_crontab(tmp_path):
    table = tmp_path / "table"
    table.write_text("5 4 * * * something-else\n")
    (tmp_path / "crontab").write_text(f'#!/bin/sh\nif [ "$1" = -l ]; then cat {table}; else cat > {table}.new && mv {table}.new {table}; fi\n')
    (tmp_path / "crontab").chmod(0o755)
    env = {"PATH": f"{tmp_path}:{os.environ['PATH']}", "BACKUP_DIR": str(tmp_path / "backups")}
    for _ in range(2):                                        # running it again replaces its line
        run(str(SCRIPT), "schedule", env=env)
    other, nightly = table.read_text().splitlines()
    assert other == "5 4 * * * something-else"
    assert nightly.startswith("0 23 * * * ") and str(SCRIPT) in nightly and str(tmp_path / "backups") in nightly
