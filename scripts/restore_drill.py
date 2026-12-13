"""Simulacro de recuperación: comprueba que un respaldo restaurado sirve.

Lo ejecuta el workflow mensual ``restore-drill.yml`` contra una base PostgreSQL
temporal (se destruye al terminar el job). Nunca toca la base de producción.

Comprueba:
- que la suma SHA-256 del archivo descifrado coincide con la del respaldo;
- que el respaldo no es más viejo que ``--max-age-days`` (por defecto 8);
- que la base restaurada tiene la tabla ``papers`` con al menos un registro;
e imprime el conteo de filas de cada tabla para dejarlo en el registro.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

STAMP = re.compile(r"(\d{8}T\d{6}Z)")


class DrillError(RuntimeError):
    pass


def verify_checksum(dump: Path, checksum_file: Path) -> str:
    expected = checksum_file.read_text(encoding="utf-8").split()[0].strip().lower()
    digest = hashlib.sha256()
    with dump.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    actual = digest.hexdigest()
    if actual != expected:
        raise DrillError("La suma SHA-256 no coincide: el respaldo está dañado o incompleto.")
    return actual


def backup_age_days(name: str, now: datetime | None = None) -> float:
    match = STAMP.search(name)
    if not match:
        raise DrillError("El nombre del respaldo no trae fecha (AAAAMMDDTHHMMSSZ).")
    taken = datetime.strptime(match.group(1), "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc)
    return ((now or datetime.now(timezone.utc)) - taken).total_seconds() / 86400


def table_counts(con) -> dict[str, int]:
    tables = [row[0] for row in con.execute(
        "SELECT table_name FROM information_schema.tables WHERE table_schema='public' AND table_type='BASE TABLE' ORDER BY table_name"
    ).fetchall()]
    counts = {}
    for table in tables:
        # Los nombres vienen del catálogo de la propia base temporal.
        counts[table] = int(con.execute(f'SELECT COUNT(*) FROM "{table}"').fetchone()[0])
    return counts


def evaluate(counts: dict[str, int], age_days: float, max_age_days: float) -> list[str]:
    problems = []
    if counts.get("papers", 0) < 1:
        problems.append("La tabla papers no existe o está vacía en la base restaurada.")
    if age_days > max_age_days:
        problems.append(f"El respaldo más reciente tiene {age_days:.1f} días (máximo {max_age_days}).")
    return problems


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dump", required=True, type=Path)
    parser.add_argument("--checksum", required=True, type=Path)
    parser.add_argument("--database-url", required=True, help="Base temporal del simulacro, nunca producción")
    parser.add_argument("--max-age-days", type=float, default=8.0)
    args = parser.parse_args(argv)
    try:
        sha = verify_checksum(args.dump, args.checksum)
        age = backup_age_days(args.dump.name)
        import psycopg

        with psycopg.connect(args.database_url) as con:
            counts = table_counts(con)
        problems = evaluate(counts, age, args.max_age_days)
    except DrillError as exc:
        print(json.dumps({"ok": False, "problems": [str(exc)]}, ensure_ascii=False))
        return 1
    print(json.dumps({"ok": not problems, "sha256": sha, "age_days": round(age, 2), "tables": counts, "problems": problems}, ensure_ascii=False, indent=2))
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
