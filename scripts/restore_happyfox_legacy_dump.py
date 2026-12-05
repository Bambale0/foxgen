#!/usr/bin/env python3
"""Restore a checksum-verified HappyFox legacy PostgreSQL dump exactly once.

The target database must be empty unless this script has already recorded the
same dump SHA-256 in happyfox_ops.legacy_restore_state. It never overwrites an
unmarked database containing user data.
"""
from __future__ import annotations

import argparse
import hashlib
import os
import re
import subprocess
import sys
from pathlib import Path

DEFAULT_POSTGRES_CONTAINER = "foxgen-postgres-1"
DEFAULT_DATABASE_NAME = "happyfox_cutover"
DEFAULT_DUMP_PATH = Path(
    "/var/backups/foxgen-happyfox/legacy-migration-20261205/legacy-production.dump"
)
DEFAULT_CHECKSUMS_PATH = DEFAULT_DUMP_PATH.with_name("SHA256SUMS")
MARKER_SCHEMA = "happyfox_ops"
MARKER_TABLE = "legacy_restore_state"
CORE_TABLES = ("users", "transactions", "generation_tasks", "saved_references")


def _run(args: list[str], *, input_text: str | None = None) -> str:
    result = subprocess.run(
        args,
        input=input_text,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=True,
        timeout=300,
    )
    return result.stdout.strip()


def _validate_identifier(value: str, label: str) -> str:
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", value):
        raise ValueError(f"{label} must be a simple SQL identifier")
    return value


def _quote_ident(value: str) -> str:
    return '"' + value.replace('"', '""') + '"'


def _sql(container: str, database: str, statement: str) -> str:
    database = _validate_identifier(database, "database name")
    command = (
        'exec psql -X -U "$POSTGRES_USER" -d '
        + database
        + " -v ON_ERROR_STOP=1 -At"
    )
    return _run(
        ["docker", "exec", "-i", container, "sh", "-lc", command],
        input_text=statement,
    )


def _ensure_database(container: str, database: str) -> None:
    database = _validate_identifier(database, "database name")
    exists = _sql(
        container,
        "postgres",
        "SELECT 1 FROM pg_database WHERE datname = '" + database + "';",
    )
    if exists == "1":
        return
    _run(
        [
            "docker",
            "exec",
            container,
            "sh",
            "-lc",
            'exec createdb -U "$POSTGRES_USER" ' + database,
        ]
    )


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _expected_sha256(dump_path: Path, checksums_path: Path) -> str:
    if not checksums_path.is_file():
        raise FileNotFoundError(f"checksum manifest is missing: {checksums_path}")
    for raw_line in checksums_path.read_text(encoding="utf-8").splitlines():
        parts = raw_line.strip().split(maxsplit=1)
        if len(parts) != 2:
            continue
        filename = parts[1].lstrip("*")
        if filename not in {dump_path.name, "./" + dump_path.name}:
            continue
        if not re.fullmatch(r"[0-9a-fA-F]{64}", parts[0]):
            raise ValueError("legacy dump checksum entry is malformed")
        return parts[0].lower()
    raise ValueError(f"checksum manifest has no entry for {dump_path.name}")


def _marker_sha256(container: str, database: str) -> str | None:
    exists = _sql(
        container,
        database,
        "SELECT to_regclass('happyfox_ops.legacy_restore_state') IS NOT NULL;",
    )
    if exists != "t":
        return None
    value = _sql(
        container,
        database,
        "SELECT dump_sha256 FROM happyfox_ops.legacy_restore_state WHERE id = 1;",
    )
    return value or None


def _database_has_user_data(container: str, database: str) -> bool:
    table_rows = _sql(
        container,
        database,
        """
        SELECT schemaname || chr(9) || tablename
        FROM pg_tables
        WHERE schemaname NOT IN ('pg_catalog', 'information_schema')
          AND NOT (
            schemaname = 'happyfox_ops'
            AND tablename = 'legacy_restore_state'
          )
        ORDER BY schemaname, tablename;
        """,
    )
    for line in table_rows.splitlines():
        if not line:
            continue
        schema, table = line.split("\t", 1)
        statement = (
            "SELECT EXISTS (SELECT 1 FROM "
            + _quote_ident(schema)
            + "."
            + _quote_ident(table)
            + " LIMIT 1);"
        )
        if _sql(container, database, statement) == "t":
            return True
    return False


def _core_tables_present(container: str, database: str) -> bool:
    checks = [
        f"to_regclass('public.{table}') IS NOT NULL" for table in CORE_TABLES
    ]
    return _sql(
        container,
        database,
        "SELECT " + " AND ".join(checks) + ";",
    ) == "t"


def _restore_archive(
    container: str,
    database: str,
    dump_path: Path,
    digest: str,
) -> None:
    remote_path = f"/tmp/happyfox-legacy-{digest[:16]}.dump"
    _run(["docker", "cp", str(dump_path), f"{container}:{remote_path}"])
    try:
        _run(["docker", "exec", container, "pg_restore", "--list", remote_path])
        postgres_user = _sql(container, "postgres", "SELECT current_user;")
        _run(
            [
                "docker",
                "exec",
                container,
                "pg_restore",
                "--clean",
                "--if-exists",
                "--exit-on-error",
                "--no-owner",
                "--no-acl",
                "-U",
                postgres_user,
                "-d",
                database,
                remote_path,
            ]
        )
    finally:
        subprocess.run(
            ["docker", "exec", container, "rm", "-f", remote_path],
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=False,
            timeout=30,
        )


def _record_marker(
    container: str,
    database: str,
    digest: str,
    source_database: str,
) -> None:
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", source_database):
        raise ValueError("source database must be a simple identifier")
    statement = f"""
    CREATE SCHEMA IF NOT EXISTS {MARKER_SCHEMA};
    CREATE TABLE IF NOT EXISTS {MARKER_SCHEMA}.{MARKER_TABLE} (
        id SMALLINT PRIMARY KEY CHECK (id = 1),
        dump_sha256 TEXT NOT NULL CHECK (dump_sha256 ~ '^[0-9a-f]{{64}}$'),
        source_database TEXT NOT NULL,
        restored_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
    );
    INSERT INTO {MARKER_SCHEMA}.{MARKER_TABLE}
        (id, dump_sha256, source_database)
    VALUES (1, '{digest}', '{source_database}')
    ON CONFLICT (id) DO NOTHING;
    """
    _sql(container, database, statement)


def restore_legacy_dump(
    *,
    container: str = DEFAULT_POSTGRES_CONTAINER,
    database: str = DEFAULT_DATABASE_NAME,
    dump_path: Path = DEFAULT_DUMP_PATH,
    checksums_path: Path = DEFAULT_CHECKSUMS_PATH,
    source_database: str = "happyfox",
) -> bool:
    """Restore once and return True; return False when the same dump is present."""
    _validate_identifier(database, "database name")
    if database in {"postgres", "template0", "template1"} or not (
        database == "happyfox" or database.startswith("happyfox_")
    ):
        raise ValueError("target database name must be HappyFox-specific")
    if not dump_path.is_file() or dump_path.stat().st_size == 0:
        raise FileNotFoundError(f"legacy dump is missing or empty: {dump_path}")

    expected = _expected_sha256(dump_path, checksums_path)
    actual = _sha256_file(dump_path)
    if actual != expected:
        raise RuntimeError("legacy dump SHA-256 does not match its checksum manifest")

    _ensure_database(container, database)
    marker = _marker_sha256(container, database)
    if marker is not None:
        if marker != actual:
            raise RuntimeError(
                "target database was restored from a different legacy dump; refusing overwrite"
            )
        if not _core_tables_present(container, database):
            raise RuntimeError("restore marker exists but required application tables are missing")
        print("legacy_restore=already_applied")
        return False

    if _database_has_user_data(container, database):
        raise RuntimeError(
            "target database contains data but has no matching restore marker; refusing to overwrite"
        )

    _restore_archive(container, database, dump_path, actual)
    if not _core_tables_present(container, database):
        raise RuntimeError("restored database is missing one or more required application tables")

    _record_marker(container, database, actual, source_database)
    print("legacy_restore=applied")
    return True


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--database-name",
        default=os.getenv("HAPPYFOX_DATABASE_NAME", DEFAULT_DATABASE_NAME),
    )
    parser.add_argument(
        "--postgres-container",
        default=os.getenv("HAPPYFOX_POSTGRES_CONTAINER", DEFAULT_POSTGRES_CONTAINER),
    )
    parser.add_argument(
        "--dump",
        type=Path,
        default=Path(os.getenv("HAPPYFOX_LEGACY_DUMP", str(DEFAULT_DUMP_PATH))),
    )
    parser.add_argument(
        "--checksums",
        type=Path,
        default=Path(
            os.getenv("HAPPYFOX_LEGACY_DUMP_CHECKSUMS", str(DEFAULT_CHECKSUMS_PATH))
        ),
    )
    parser.add_argument(
        "--source-database",
        default=os.getenv("HAPPYFOX_LEGACY_SOURCE_DATABASE", "happyfox"),
    )
    args = parser.parse_args()
    try:
        restore_legacy_dump(
            container=args.postgres_container,
            database=args.database_name,
            dump_path=args.dump,
            checksums_path=args.checksums,
            source_database=args.source_database,
        )
    except (OSError, ValueError, RuntimeError, subprocess.CalledProcessError) as exc:
        print(f"legacy_restore_error={exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
