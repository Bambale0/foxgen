from __future__ import annotations

from pathlib import Path

import pytest

from scripts import validate_happyfox_legacy_media as media


def test_normalize_host_handles_unicode_and_punycode() -> None:
    assert media.normalize_host("alena.нейроныч.online") == (
        "alena.xn--e1aikcel5c5a.online"
    )


def test_local_path_for_legacy_url_maps_to_uploads_root(tmp_path: Path) -> None:
    path = media.local_path_for_legacy_url(
        "https://alena.xn--e1aikcel5c5a.online/uploads/refs/image/1/a.png",
        tmp_path,
    )

    assert path == tmp_path / "refs" / "image" / "1" / "a.png"


@pytest.mark.parametrize(
    "url",
    (
        "https://alena.xn--e1aikcel5c5a.online/uploads/../secrets.txt",
        "https://alena.xn--e1aikcel5c5a.online/uploads/%2e%2e/secrets.txt",
    ),
)
def test_local_path_for_legacy_url_rejects_traversal(
    url: str, tmp_path: Path
) -> None:
    with pytest.raises(ValueError, match="unsafe upload path"):
        media.local_path_for_legacy_url(url, tmp_path)


def test_record_urls_extracts_primary_and_json_array_urls() -> None:
    urls = media.record_urls(
        {
            "url": "https://alena.xn--e1aikcel5c5a.online/uploads/a.png",
            "urls": '["https://alena.xn--e1aikcel5c5a.online/uploads/b.png"]',
        }
    )

    assert urls == [
        "https://alena.xn--e1aikcel5c5a.online/uploads/a.png",
        "https://alena.xn--e1aikcel5c5a.online/uploads/b.png",
    ]


def test_missing_media_prevents_url_rewrite(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        media,
        "_load_records",
        lambda *_args: [
            {
                "table": "saved_references",
                "id": 1,
                "url": "https://alena.xn--e1aikcel5c5a.online/uploads/missing.png",
            }
        ],
    )
    monkeypatch.setattr(
        media,
        "_sql",
        lambda *_args: pytest.fail("URLs must not be rewritten while media is missing"),
    )

    with pytest.raises(RuntimeError, match="media files are missing"):
        media.validate_legacy_media(
            container="postgres",
            database="happyfox_test",
            uploads_dir=tmp_path,
            new_origin="https://api.happy-fox.online",
            rewrite_old_origin=True,
        )


def test_all_media_must_exist_before_rewrite(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    target = tmp_path / "refs" / "image" / "1" / "a.png"
    target.parent.mkdir(parents=True)
    target.write_bytes(b"image")
    calls: list[str] = []
    records = [
        [
            {
                "table": "saved_references",
                "id": 1,
                "url": "https://alena.нейроныч.online/uploads/refs/image/1/a.png",
            }
        ],
        [],
    ]
    monkeypatch.setattr(media, "_load_records", lambda *_args: records.pop(0))
    monkeypatch.setattr(
        media,
        "_sql",
        lambda _container, _database, statement: calls.append(statement) or "",
    )

    count, missing = media.validate_legacy_media(
        container="postgres",
        database="happyfox_test",
        uploads_dir=tmp_path,
        new_origin="https://api.happy-fox.online",
        rewrite_old_origin=True,
    )

    assert count == 1
    assert missing == 0
    assert len(calls) == 1
    assert "https://api.happy-fox.online" in calls[0]
    assert "https://alena.xn--e1aikcel5c5a.online" in calls[0]


def test_no_legacy_media_refs_does_not_issue_update(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(media, "_load_records", lambda *_args: [])
    monkeypatch.setattr(
        media,
        "_sql",
        lambda *_args: pytest.fail("no legacy references means no SQL update"),
    )

    count, missing = media.validate_legacy_media(
        container="postgres",
        database="happyfox_test",
        uploads_dir=tmp_path,
        new_origin="https://api.happy-fox.online",
        rewrite_old_origin=True,
    )

    assert count == 0
    assert missing == 0
