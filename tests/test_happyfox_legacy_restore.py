from __future__ import annotations

import hashlib
from pathlib import Path

import pytest

from scripts import restore_happyfox_legacy_dump as restore


def _dump_and_checksums(tmp_path: Path) -> tuple[Path, Path, str]:
    dump = tmp_path / "legacy-production.dump"
    payload = b"verified-postgresql-custom-format-dump"
    dump.write_bytes(payload)
    digest = hashlib.sha256(payload).hexdigest()
    checksums = tmp_path / "SHA256SUMS"
    checksums.write_text(f"{digest}  {dump.name}\n", encoding="utf-8")
    return dump, checksums, digest


def test_expected_sha256_reads_only_the_named_dump(tmp_path: Path) -> None:
    dump, checksums, digest = _dump_and_checksums(tmp_path)

    assert restore._expected_sha256(dump, checksums) == digest


def test_checksum_mismatch_fails_before_database_access(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    dump, checksums, _ = _dump_and_checksums(tmp_path)
    checksums.write_text(f"{'0' * 64}  {dump.name}\n", encoding="utf-8")
    touched: list[str] = []
    monkeypatch.setattr(
        restore,
        "_ensure_database",
        lambda *_args: touched.append("database"),
    )

    with pytest.raises(RuntimeError, match="SHA-256"):
        restore.restore_legacy_dump(
            database="happyfox_test",
            dump_path=dump,
            checksums_path=checksums,
        )

    assert touched == []


def test_same_dump_is_idempotent_and_never_restored_twice(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    dump, checksums, digest = _dump_and_checksums(tmp_path)
    monkeypatch.setattr(restore, "_ensure_database", lambda *_args: None)
    monkeypatch.setattr(restore, "_marker_sha256", lambda *_args: digest)
    monkeypatch.setattr(restore, "_core_tables_present", lambda *_args: True)
    monkeypatch.setattr(
        restore,
        "_database_has_user_data",
        lambda *_args: pytest.fail("idempotent restore must not inspect or overwrite data"),
    )
    monkeypatch.setattr(
        restore,
        "_restore_archive",
        lambda *_args: pytest.fail("the same dump must not be restored twice"),
    )

    assert (
        restore.restore_legacy_dump(
            database="happyfox_test",
            dump_path=dump,
            checksums_path=checksums,
        )
        is False
    )


def test_different_dump_marker_refuses_overwrite(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    dump, checksums, _ = _dump_and_checksums(tmp_path)
    monkeypatch.setattr(restore, "_ensure_database", lambda *_args: None)
    monkeypatch.setattr(restore, "_marker_sha256", lambda *_args: "f" * 64)

    with pytest.raises(RuntimeError, match="different legacy dump"):
        restore.restore_legacy_dump(
            database="happyfox_test",
            dump_path=dump,
            checksums_path=checksums,
        )


def test_unmarked_nonempty_database_refuses_overwrite(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    dump, checksums, _ = _dump_and_checksums(tmp_path)
    monkeypatch.setattr(restore, "_ensure_database", lambda *_args: None)
    monkeypatch.setattr(restore, "_marker_sha256", lambda *_args: None)
    monkeypatch.setattr(restore, "_database_has_user_data", lambda *_args: True)
    monkeypatch.setattr(
        restore,
        "_restore_archive",
        lambda *_args: pytest.fail("nonempty database must never be overwritten"),
    )

    with pytest.raises(RuntimeError, match="refusing to overwrite"):
        restore.restore_legacy_dump(
            database="happyfox_test",
            dump_path=dump,
            checksums_path=checksums,
        )


def test_empty_database_restores_once_and_records_marker(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    dump, checksums, digest = _dump_and_checksums(tmp_path)
    restored: list[str] = []
    recorded: list[tuple[str, str]] = []
    monkeypatch.setattr(restore, "_ensure_database", lambda *_args: None)
    monkeypatch.setattr(restore, "_marker_sha256", lambda *_args: None)
    monkeypatch.setattr(restore, "_database_has_user_data", lambda *_args: False)
    monkeypatch.setattr(
        restore,
        "_restore_archive",
        lambda _container, _database, _dump, actual: restored.append(actual),
    )
    monkeypatch.setattr(restore, "_core_tables_present", lambda *_args: True)
    monkeypatch.setattr(
        restore,
        "_record_marker",
        lambda _container, _database, actual, source: recorded.append((actual, source)),
    )

    assert (
        restore.restore_legacy_dump(
            database="happyfox_test",
            dump_path=dump,
            checksums_path=checksums,
            source_database="happyfox",
        )
        is True
    )
    assert restored == [digest]
    assert recorded == [(digest, "happyfox")]


def test_restore_does_not_record_marker_if_core_tables_are_missing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    dump, checksums, _ = _dump_and_checksums(tmp_path)
    recorded: list[str] = []
    monkeypatch.setattr(restore, "_ensure_database", lambda *_args: None)
    monkeypatch.setattr(restore, "_marker_sha256", lambda *_args: None)
    monkeypatch.setattr(restore, "_database_has_user_data", lambda *_args: False)
    monkeypatch.setattr(restore, "_restore_archive", lambda *_args: None)
    monkeypatch.setattr(restore, "_core_tables_present", lambda *_args: False)
    monkeypatch.setattr(
        restore, "_record_marker", lambda *_args: recorded.append("recorded")
    )

    with pytest.raises(RuntimeError, match="required application tables"):
        restore.restore_legacy_dump(
            database="happyfox_test",
            dump_path=dump,
            checksums_path=checksums,
        )

    assert recorded == []


@pytest.mark.parametrize("database", ("", "bad-name", "1starts-with-digit", "a;DROP"))
def test_database_name_must_be_a_simple_identifier(database: str) -> None:
    with pytest.raises(ValueError, match="simple SQL identifier"):
        restore._validate_identifier(database, "database name")


@pytest.mark.parametrize("database", ("postgres", "template0", "template1", "foxgen"))
def test_restore_target_must_be_happyfox_specific(
    database: str, tmp_path: Path
) -> None:
    dump, checksums, _ = _dump_and_checksums(tmp_path)

    with pytest.raises(ValueError, match="HappyFox-specific"):
        restore.restore_legacy_dump(
            database=database,
            dump_path=dump,
            checksums_path=checksums,
        )
