from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from scripts import backup_postgres as backup

pytestmark = pytest.mark.unit

SECRET = "contrasena-super-secreta"
URL = f"postgresql://orion_user:{SECRET}@db.example.test:6543/postgres?sslmode=require"
LISTING = "\n".join(
    [
        ";; Archive created",
        "3401; 0 16390 TABLE DATA public papers postgres",
        "3402; 0 16400 TABLE DATA public paper_external_ids postgres",
    ]
)


def fake_runner(calls, *, listing=LISTING, dump_rc=0, write=True):
    def run(command, env, capture_output, text, check):
        calls.append((command, env))
        if command[0] == "pg_dump":
            if write:
                Path(command[command.index("--file") + 1]).write_bytes(b"PGDMP-fake")
            return subprocess.CompletedProcess(command, dump_rc, "", "")
        return subprocess.CompletedProcess(command, 0, listing, "")

    return run


def found(_tool):
    return "/usr/bin/tool"


def test_backup_never_puts_credentials_in_arguments_or_output(tmp_path, capsys, monkeypatch):
    calls = []
    result = backup.backup_postgres(URL, tmp_path / "a.dump", runner=fake_runner(calls), which=found)
    for command, env in calls:
        assert all(SECRET not in part and "postgresql://" not in part for part in command)
        assert env["PGPASSWORD"] == SECRET
        assert env["PGHOST"] == "db.example.test"
        assert env["PGPORT"] == "6543"
        assert env["PGSSLMODE"] == "require"
        assert "DATABASE_URL" not in env
    assert result["tables"] == ["paper_external_ids", "papers"]
    assert SECRET not in str(result)
    assert (tmp_path / "a.dump").stat().st_mode & 0o777 == 0o600
    assert (tmp_path / "a.dump.sha256").read_text().endswith("  a.dump\n")


def test_backup_is_removed_when_papers_table_is_missing(tmp_path):
    with pytest.raises(backup.BackupError, match="papers"):
        backup.backup_postgres(
            URL, tmp_path / "b.dump", runner=fake_runner([], listing="1; TABLE DATA public other x"), which=found
        )
    assert not (tmp_path / "b.dump").exists()


def test_failed_dump_leaves_no_file_and_hides_secret(tmp_path):
    with pytest.raises(backup.BackupError) as error:
        backup.backup_postgres(URL, tmp_path / "c.dump", runner=fake_runner([], dump_rc=1), which=found)
    assert SECRET not in str(error.value)
    assert not (tmp_path / "c.dump").exists()


def test_existing_backup_is_never_overwritten(tmp_path):
    target = tmp_path / "d.dump"
    target.write_bytes(b"previo")
    with pytest.raises(backup.BackupError, match="Ya existe"):
        backup.backup_postgres(URL, target, runner=fake_runner([]), which=found)
    assert target.read_bytes() == b"previo"


def test_missing_tools_give_mac_instructions(tmp_path):
    with pytest.raises(backup.BackupError, match="brew install libpq"):
        backup.backup_postgres(URL, tmp_path / "e.dump", runner=fake_runner([]), which=lambda _t: None)


@pytest.mark.parametrize("bad", ["", "mysql://u:p@h/db", "postgresql://u:p@/db", "postgresql://u:p@h/"])
def test_invalid_urls_are_rejected_without_echoing_them(bad):
    with pytest.raises(backup.BackupError) as error:
        backup.connection_environment(bad)
    assert "p@" not in str(error.value)


def test_main_requires_database_url(monkeypatch, capsys):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    assert backup.main([]) == 2
    assert "read -rs DATABASE_URL" in capsys.readouterr().err
