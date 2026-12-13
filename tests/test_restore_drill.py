from datetime import datetime, timezone
import hashlib

import pytest

from scripts import restore_drill


def test_checksum_and_age(tmp_path):
    dump = tmp_path / "orion_pio_20261206T093000Z.dump"
    dump.write_bytes(b"backup-bytes")
    good = tmp_path / "good.sha256"
    good.write_text(hashlib.sha256(b"backup-bytes").hexdigest() + "  " + dump.name + "\n")
    assert restore_drill.verify_checksum(dump, good) == hashlib.sha256(b"backup-bytes").hexdigest()
    bad = tmp_path / "bad.sha256"
    bad.write_text("0" * 64)
    with pytest.raises(restore_drill.DrillError, match="SHA-256"):
        restore_drill.verify_checksum(dump, bad)
    now = datetime(2026, 12, 13, 9, 30, tzinfo=timezone.utc)
    assert restore_drill.backup_age_days(dump.name, now) == pytest.approx(7.0)
    with pytest.raises(restore_drill.DrillError):
        restore_drill.backup_age_days("sin-fecha.dump")


def test_evaluate_and_counts():
    assert restore_drill.evaluate({"papers": 149}, 2, 8) == []
    problems = restore_drill.evaluate({"papers": 0}, 9.5, 8)
    assert len(problems) == 2 and "papers" in problems[0] and "9.5" in problems[1]

    class Con:
        def execute(self, sql):
            class R:
                def __init__(self, rows): self.rows = rows
                def fetchall(self): return self.rows
                def fetchone(self): return self.rows[0]
            if "information_schema" in sql:
                return R([("papers",), ("orion_alerts",)])
            return R([(3 if '"papers"' in sql else 0,)])

    assert restore_drill.table_counts(Con()) == {"papers": 3, "orion_alerts": 0}


def test_main_reports_corrupt_backup_without_touching_database(tmp_path, capsys):
    dump = tmp_path / "orion_pio_20261206T093000Z.dump"
    dump.write_bytes(b"x")
    checksum = tmp_path / "c.sha256"
    checksum.write_text("f" * 64)
    assert restore_drill.main(["--dump", str(dump), "--checksum", str(checksum), "--database-url", "postgresql://never/used"]) == 1
    assert '"ok": false' in capsys.readouterr().out
