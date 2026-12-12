"""Respaldo independiente de la base PostgreSQL de Orión.

Uso (desde la carpeta servidor):
    read -rs DATABASE_URL && export DATABASE_URL
    python scripts/backup_postgres.py --output-dir ~/Orion-Respaldos

Solo lee la base. La contraseña nunca se pasa en la línea de comandos ni se
imprime: viaja a pg_dump en variables PG* del proceso hijo. El archivo queda
con permisos 600, con su suma SHA-256, y se verifica con pg_restore --list.
"""
from __future__ import annotations

import argparse
import hashlib
import os
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

REQUIRED_TABLE = "papers"


class BackupError(RuntimeError):
    """Error de respaldo cuyo mensaje nunca contiene credenciales."""


def connection_environment(database_url: str, base_env: dict[str, str] | None = None) -> dict[str, str]:
    parsed = urlsplit((database_url or "").strip())
    if parsed.scheme not in {"postgresql", "postgres"}:
        raise BackupError("DATABASE_URL debe empezar con postgresql:// o postgres://")
    database = parsed.path.lstrip("/")
    if not parsed.hostname or not database:
        raise BackupError("DATABASE_URL debe incluir el servidor y el nombre de la base")
    env = dict(os.environ if base_env is None else base_env)
    env.pop("DATABASE_URL", None)
    env.update({"PGHOST": parsed.hostname, "PGDATABASE": unquote(database)})
    if parsed.port:
        env["PGPORT"] = str(parsed.port)
    if parsed.username:
        env["PGUSER"] = unquote(parsed.username)
    if parsed.password:
        env["PGPASSWORD"] = unquote(parsed.password)
    sslmode = parse_qs(parsed.query).get("sslmode")
    env["PGSSLMODE"] = sslmode[0] if sslmode else env.get("PGSSLMODE", "require")
    return env


def default_destination(directory: Path) -> Path:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    return directory / f"orion_pio_{stamp}.dump"


def _run(command: list[str], env: dict[str, str], runner) -> subprocess.CompletedProcess:
    try:
        return runner(command, env=env, capture_output=True, text=True, check=False)
    except FileNotFoundError:
        raise BackupError(
            f"No se encontró {command[0]}. En Mac: brew install libpq y añade su carpeta bin al PATH."
        ) from None


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def backup_postgres(
    database_url: str,
    destination: Path,
    *,
    runner=subprocess.run,
    which=shutil.which,
) -> dict:
    destination = destination.expanduser().resolve()
    if destination.exists():
        raise BackupError(f"Ya existe un respaldo con ese nombre: {destination}")
    for tool in ("pg_dump", "pg_restore"):
        if which(tool) is None:
            raise BackupError(
                f"No se encontró {tool}. En Mac: brew install libpq y añade su carpeta bin al PATH."
            )
    env = connection_environment(database_url)
    destination.parent.mkdir(parents=True, exist_ok=True)
    dump = _run(
        ["pg_dump", "--format=custom", "--no-owner", "--no-privileges", "--file", str(destination)],
        env,
        runner,
    )
    if dump.returncode != 0:
        destination.unlink(missing_ok=True)
        raise BackupError("pg_dump falló. Revisa la conexión y que la versión de pg_dump sea igual o mayor que la del servidor.")
    if not destination.is_file() or destination.stat().st_size == 0:
        destination.unlink(missing_ok=True)
        raise BackupError("pg_dump no produjo un archivo de respaldo.")
    os.chmod(destination, 0o600)
    listing = _run(["pg_restore", "--list", str(destination)], env, runner)
    tables = sorted(
        {
            parts[-2]
            for line in (listing.stdout or "").splitlines()
            if " TABLE DATA " in line and len(parts := line.split()) >= 2
        }
    )
    if listing.returncode != 0 or REQUIRED_TABLE not in tables:
        destination.unlink(missing_ok=True)
        raise BackupError(f"El respaldo no pasó la verificación: falta la tabla {REQUIRED_TABLE}.")
    checksum = _sha256(destination)
    checksum_path = destination.with_name(destination.name + ".sha256")
    checksum_path.write_text(f"{checksum}  {destination.name}\n", encoding="utf-8")
    os.chmod(checksum_path, 0o600)
    return {
        "file": str(destination),
        "bytes": destination.stat().st_size,
        "sha256": checksum,
        "tables": tables,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Respaldo de solo lectura de PostgreSQL para Orión")
    parser.add_argument("--output-dir", type=Path, default=Path("backups"))
    parser.add_argument("--output", type=Path, help="Ruta exacta del archivo .dump")
    args = parser.parse_args(argv)
    database_url = os.environ.get("DATABASE_URL", "")
    if not database_url.strip():
        print("Falta DATABASE_URL en el entorno. Usa: read -rs DATABASE_URL && export DATABASE_URL", file=sys.stderr)
        return 2
    try:
        result = backup_postgres(database_url, args.output or default_destination(args.output_dir))
    except BackupError as exc:
        print(f"Respaldo no creado: {exc}", file=sys.stderr)
        return 1
    print(f"Respaldo creado: {result['file']}")
    print(f"Tamaño: {result['bytes']} bytes")
    print(f"SHA-256: {result['sha256']}")
    print(f"Tablas en el respaldo: {', '.join(result["tables"])}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
