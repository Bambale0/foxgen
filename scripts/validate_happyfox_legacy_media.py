#!/usr/bin/env python3
"""Verify and re-home legacy HappyFox media URLs before production startup."""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path, PurePosixPath
from urllib.parse import unquote, urlsplit, urlunsplit

DEFAULT_POSTGRES_CONTAINER = "foxgen-postgres-1"
DEFAULT_DATABASE_NAME = "happyfox_cutover"
DEFAULT_NEW_ORIGIN = "https://api.happy-fox.online"
OLD_MEDIA_HOSTS = {"alena.xn--e1aikcel5c5a.online"}
URL_QUERY = """
SELECT json_build_object(
    'table', 'saved_references',
    'id', id,
    'url', file_url
)::text
FROM public.saved_references
WHERE file_url IS NOT NULL AND file_url <> ''
UNION ALL
SELECT json_build_object(
    'table', 'generation_tasks',
    'id', id,
    'url', result_url,
    'urls', result_urls
)::text
FROM public.generation_tasks
WHERE (result_url IS NOT NULL AND result_url <> '')
   OR (result_urls IS NOT NULL AND result_urls <> '');
"""


def _run(args: list[str], *, input_text: str | None = None) -> str:
    result = subprocess.run(
        args,
        input=input_text,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=True,
        timeout=120,
    )
    return result.stdout.strip()


def _validate_identifier(value: str, label: str) -> str:
    import re

    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", value):
        raise ValueError(f"{label} must be a simple SQL identifier")
    if label == "database name" and value in {"postgres", "template0", "template1"}:
        raise ValueError("refusing to inspect a PostgreSQL system database")
    return value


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


def normalize_host(host: str | None) -> str:
    if not host:
        return ""
    try:
        return host.encode("idna").decode("ascii").lower().rstrip(".")
    except UnicodeError:
        return host.lower().rstrip(".")


def _walk_strings(value: object):
    if isinstance(value, str):
        candidate = value.strip()
        if candidate.startswith(("http://", "https://")):
            yield candidate
    elif isinstance(value, list):
        for item in value:
            yield from _walk_strings(item)
    elif isinstance(value, dict):
        for item in value.values():
            yield from _walk_strings(item)


def record_urls(record: dict[str, object]) -> list[str]:
    urls = list(_walk_strings(record.get("url")))
    raw_many = record.get("urls")
    if isinstance(raw_many, str):
        try:
            raw_many = json.loads(raw_many)
        except json.JSONDecodeError:
            pass
    urls.extend(_walk_strings(raw_many))
    return list(dict.fromkeys(urls))


def local_path_for_legacy_url(url: str, uploads_dir: Path) -> Path | None:
    parsed = urlsplit(url)
    if normalize_host(parsed.hostname) not in OLD_MEDIA_HOSTS:
        return None
    if not parsed.path.startswith("/uploads/"):
        raise ValueError("legacy media URL does not use the expected /uploads/ path")

    relative = PurePosixPath(unquote(parsed.path[len("/uploads/") :]))
    if relative.is_absolute() or not relative.parts or any(
        part in {"", ".", ".."} for part in relative.parts
    ):
        raise ValueError("legacy media URL contains an unsafe upload path")

    root = uploads_dir.resolve()
    candidate = (root / Path(*relative.parts)).resolve()
    try:
        candidate.relative_to(root)
    except ValueError as exc:
        raise ValueError("legacy media URL escapes the uploads directory") from exc
    return candidate


def _load_records(container: str, database: str) -> list[dict[str, object]]:
    output = _sql(container, database, URL_QUERY)
    records: list[dict[str, object]] = []
    for line in output.splitlines():
        if line.strip():
            value = json.loads(line)
            if isinstance(value, dict):
                records.append(value)
    return records


def _rewrite_sql(new_origin: str) -> str:
    parsed = urlsplit(new_origin.rstrip("/"))
    if (
        parsed.scheme != "https"
        or not parsed.hostname
        or parsed.username
        or parsed.password
        or parsed.path not in {"", "/"}
        or parsed.query
        or parsed.fragment
    ):
        raise ValueError("new media origin must be a plain HTTPS origin")

    canonical = urlunsplit(("https", parsed.netloc, "", "", ""))
    old_origins = (
        "https://alena.xn--e1aikcel5c5a.online",
        "http://alena.xn--e1aikcel5c5a.online",
        "https://alena.нейроныч.online",
        "http://alena.нейроныч.online",
    )

    def expression(column: str) -> str:
        value = column
        for old in old_origins:
            value = f"replace({value}, '{old}', '{canonical}')"
        return value

    return f"""
    BEGIN;
    UPDATE public.saved_references
       SET file_url = {expression("file_url")}
     WHERE file_url ILIKE '%alena.%';
    UPDATE public.generation_tasks
       SET result_url = CASE
           WHEN result_url ILIKE '%alena.%' THEN {expression("result_url")}
           ELSE result_url
       END,
       result_urls = CASE
           WHEN result_urls ILIKE '%alena.%' THEN {expression("result_urls")}
           ELSE result_urls
       END
     WHERE result_url ILIKE '%alena.%' OR result_urls ILIKE '%alena.%';
    COMMIT;
    """


def validate_legacy_media(
    *,
    container: str,
    database: str,
    uploads_dir: Path,
    new_origin: str,
    rewrite_old_origin: bool = False,
) -> tuple[int, int]:
    records = _load_records(container, database)
    checked: set[tuple[str, str, str]] = set()
    missing: list[Path] = []
    legacy_count = 0

    for record in records:
        table = str(record.get("table") or "")
        row_id = str(record.get("id") or "")
        for url in record_urls(record):
            parsed = urlsplit(url)
            if normalize_host(parsed.hostname) not in OLD_MEDIA_HOSTS:
                continue
            key = (table, row_id, url)
            if key in checked:
                continue
            checked.add(key)
            legacy_count += 1
            candidate = local_path_for_legacy_url(url, uploads_dir)
            if candidate is None or not candidate.is_file() or candidate.stat().st_size == 0:
                if candidate is not None:
                    missing.append(candidate)

    print(f"legacy_media_references={legacy_count}")
    print(f"legacy_media_missing={len(missing)}")
    if missing:
        extensions = sorted({path.suffix.lower() or "[none]" for path in missing})
        print("legacy_media_missing_extensions=" + ",".join(extensions))
        raise RuntimeError(
            "legacy media files are missing; refusing to rewrite URLs or start production"
        )

    if legacy_count and rewrite_old_origin:
        _sql(container, database, _rewrite_sql(new_origin))
        remaining_records = _load_records(container, database)
        remaining = [
            url
            for record in remaining_records
            for url in record_urls(record)
            if normalize_host(urlsplit(url).hostname) in OLD_MEDIA_HOSTS
        ]
        if remaining:
            raise RuntimeError(
                "legacy media URL rewrite did not remove every old-origin reference"
            )
        print("legacy_media_urls_rewritten=yes")
    elif legacy_count:
        print("legacy_media_urls_rewritten=no")
    else:
        print("legacy_media_urls_rewritten=not-needed")

    return legacy_count, len(missing)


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
        "--uploads-dir",
        type=Path,
        default=Path("static/uploads"),
    )
    parser.add_argument(
        "--new-origin",
        default=os.getenv("HAPPYFOX_API_ORIGIN", DEFAULT_NEW_ORIGIN),
    )
    parser.add_argument("--rewrite-old-origin", action="store_true")
    args = parser.parse_args()
    try:
        validate_legacy_media(
            container=args.postgres_container,
            database=args.database_name,
            uploads_dir=args.uploads_dir,
            new_origin=args.new_origin,
            rewrite_old_origin=args.rewrite_old_origin,
        )
    except (OSError, ValueError, RuntimeError, subprocess.CalledProcessError) as exc:
        print(f"legacy_media_error={exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
