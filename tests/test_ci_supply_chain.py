from __future__ import annotations

import re
from pathlib import Path

import pytest


pytestmark = pytest.mark.integration

WORKFLOW_DIRECTORY = Path(".github/workflows")
USE_PATTERN = re.compile(
    r"^\s*-?\s*uses:\s*([^\s@]+)@([^\s#]+)(?:\s+#\s*(\S+))?\s*$",
    re.MULTILINE,
)
FULL_SHA_PATTERN = re.compile(r"[0-9a-f]{40}")
from tests.schedule_contract import assert_schedule, load_contract

OPERATIONAL_WORKFLOWS = (
    "daily-radar.yml",
    "weekly-radar.yml",
    "orion-health-monitor.yml",
    "cloud-harvest.yml",
)


def _workflows() -> list[Path]:
    workflows = sorted(WORKFLOW_DIRECTORY.glob("*.yml"))
    assert workflows
    return workflows


def test_all_external_actions_are_pinned_to_documented_full_shas():
    found_action = False

    for workflow in _workflows():
        contents = workflow.read_text(encoding="utf-8")
        for repository, revision, documented_tag in USE_PATTERN.findall(contents):
            if repository.startswith("./"):
                continue
            found_action = True
            assert FULL_SHA_PATTERN.fullmatch(revision), (
                f"{workflow}: {repository} must use a full commit SHA"
            )
            assert documented_tag and re.fullmatch(r"v\d+(?:\.\d+)*", documented_tag), (
                f"{workflow}: {repository} must retain its release tag as a comment"
            )

    assert found_action


def test_every_checkout_disables_persisted_credentials():
    for workflow in _workflows():
        contents = workflow.read_text(encoding="utf-8")
        checkout_count = sum(
            repository == "actions/checkout"
            for repository, _, _ in USE_PATTERN.findall(contents)
        )
        assert contents.count("persist-credentials: false") == checkout_count


def test_normal_workflows_have_read_only_permissions_and_no_pushes():
    for workflow in _workflows():
        contents = workflow.read_text(encoding="utf-8")
        assert "contents: read" in contents
        assert "contents: write" not in contents
        assert "packages: write" not in contents
        assert "pull-requests: write" not in contents
        assert "git push" not in contents
        assert not re.search(r"\becho\b[^\n]*\$\{\{\s*secrets\.", contents)
        assert not re.search(r"\brun:\s*[^\n]*\$\{\{\s*github\.event", contents)

        if workflow.name != "codeql.yml":
            assert "security-events: write" not in contents


def test_codeql_has_only_required_elevated_permission_and_python_language():
    contents = (WORKFLOW_DIRECTORY / "codeql.yml").read_text(encoding="utf-8")

    assert contents.count("security-events: write") == 1
    assert "contents: read" in contents
    assert re.search(r"languages:\s*python\b", contents)
    assert "pull_request:" in contents
    assert re.search(r"push:\s*\n\s+branches:\s*\n\s+- main", contents)
    assert "schedule:" in contents
    assert "actions: write" not in contents
    assert "checks: write" not in contents


def test_dependency_audit_is_secret_free_read_only_and_unsuppressed():
    contents = (WORKFLOW_DIRECTORY / "dependency-audit.yml").read_text(
        encoding="utf-8"
    )

    assert 'python-version: "3.12"' in contents
    assert "contents: read" in contents
    assert "pull_request:" in contents
    assert "workflow_dispatch:" in contents
    assert "schedule:" in contents
    assert "requirements.txt" in contents
    assert "pip_audit" in contents
    assert "secrets." not in contents
    assert "DATABASE_URL" not in contents
    assert "ORION_API_KEY" not in contents
    assert "--ignore-vuln" not in contents
    assert "continue-on-error" not in contents


def test_operational_schedules_remain_unchanged():
    contract = load_contract()
    assert set(OPERATIONAL_WORKFLOWS) <= set(contract)
    assert contract["daily-radar.yml"]["cron"] == ["0 10 * * *"]
    assert contract["weekly-radar.yml"]["cron"] == ["0 12 * * 5"]
    assert contract["orion-health-monitor.yml"]["cron"] == ["17 * * * *"]
    assert contract["cloud-harvest.yml"]["cron"] == ["0 11 * * *", "23 2,8,14,20 * * *"]
    for filename in OPERATIONAL_WORKFLOWS:
        assert_schedule(filename)


def test_every_scheduled_workflow_is_declared_or_quality_only():
    contract = load_contract()
    quality_only = {"codeql.yml", "dependency-audit.yml"}
    for workflow in _workflows():
        text = workflow.read_text(encoding="utf-8")
        if "schedule:" in text and workflow.name not in quality_only:
            assert workflow.name in contract, f"{workflow.name} tiene horario sin declarar"



def test_ci_tests_the_production_docker_python_version():
    dockerfile = Path("Dockerfile").read_text(encoding="utf-8")
    match = re.search(r"^FROM python:(\d+\.\d+)-slim", dockerfile, re.MULTILINE)
    assert match, "El Dockerfile debe usar una imagen python:X.Y-slim"
    ci = (WORKFLOW_DIRECTORY / "orion-v3-ci.yml").read_text(encoding="utf-8")
    assert f'"{match.group(1)}"' in ci, "El CI debe probar la versión de Python de producción"
    assert '"3.12"' in ci


def test_all_database_writers_share_one_concurrency_group():
    for filename in ("daily-radar.yml", "weekly-radar.yml", "cloud-harvest.yml"):
        contents = (WORKFLOW_DIRECTORY / filename).read_text(encoding="utf-8")
        assert "group: orion-harvest-writers" in contents, filename
        assert "cancel-in-progress: false" in contents, filename


def test_workflows_only_receive_secrets_the_code_uses():
    daily = (WORKFLOW_DIRECTORY / "daily-radar.yml").read_text(encoding="utf-8")
    assert "COURTLISTENER_API_TOKEN" not in daily


def test_local_databases_and_reports_are_never_committed():
    ignored = Path(".gitignore").read_text(encoding="utf-8").splitlines()
    for pattern in ("*.db", "*.sqlite", "*.sqlite3", "*.dump", "reports/"):
        assert pattern in ignored, pattern


def test_postgres_backup_is_encrypted_read_only_and_never_uploads_plain_dumps():
    contents = (WORKFLOW_DIRECTORY / "postgres-backup.yml").read_text(encoding="utf-8")

    assert_schedule("postgres-backup.yml")
    assert "contents: read" in contents
    assert "BACKUP_PASSPHRASE" in contents
    assert "--symmetric --cipher-algo AES256" in contents
    assert "--passphrase-fd 3" in contents
    assert "rm -f backup-out/*.dump" in contents
    assert "path: backup-encrypted/" in contents
    assert "backup-out/" not in contents.split("Upload encrypted backup", 1)[1]
    assert "git push" not in contents
    require = contents.index("Require encryption passphrase")
    assert require < contents.index("scripts/backup_postgres.py")
