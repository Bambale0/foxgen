import json

import pytest

from bot import schema_migrations


class Cursor:
    def __init__(self, row):
        self.row = row

    async def fetchone(self):
        return self.row


class FakeConnection:
    def __init__(self, value):
        self.value = value
        self.row_factory = None
        self.updated = None
        self.statements = []

    async def execute(self, statement, params=()):
        self.statements.append((statement, params))
        if statement.lstrip().startswith("SELECT value FROM bot_settings"):
            return Cursor({"value": self.value} if self.value is not None else None)
        if statement.lstrip().startswith("UPDATE bot_settings"):
            self.updated = params[0]
            self.value = params[0]
            return Cursor(None)
        return Cursor(None)


@pytest.mark.asyncio
async def test_neironych_v1_settings_migrate_to_v2_without_changing_flags(monkeypatch):
    legacy = {
        "version": 1,
        "media_enabled": True,
        "text_enabled": False,
        "text_model": "gpt-5.6-luna",
        "updated_by": 123,
    }
    connection = FakeConnection(json.dumps(legacy))
    monkeypatch.setattr(schema_migrations, "_execute_schema_ddl", lambda *_args: _noop())
    await schema_migrations._neironych_model_catalog_routing_v2(connection)

    upgraded = json.loads(connection.updated)
    assert upgraded["version"] == 2
    assert upgraded["media_enabled"] is True
    assert upgraded["text_enabled"] is False
    assert upgraded["text_model"] == "glm-5.3-flash"
    assert upgraded["model_routes"] == {}
    assert upgraded["updated_by"] == 123


async def _noop():
    return None


@pytest.mark.asyncio
async def test_neironych_v2_settings_migration_is_idempotent(monkeypatch):
    current = {
        "version": 2,
        "media_enabled": True,
        "text_enabled": True,
        "text_model": "gpt-6.2-sol",
        "model_routes": {"banana_pro": "nano-banana-pro"},
    }
    connection = FakeConnection(json.dumps(current))
    monkeypatch.setattr(schema_migrations, "_execute_schema_ddl", lambda *_args: _noop())
    await schema_migrations._neironych_model_catalog_routing_v2(connection)
    assert connection.updated is None


@pytest.mark.asyncio
async def test_neironych_invalid_settings_fail_closed(monkeypatch):
    connection = FakeConnection("{not-json")
    monkeypatch.setattr(schema_migrations, "_execute_schema_ddl", lambda *_args: _noop())
    with pytest.raises(RuntimeError, match="invalid Neironych"):
        await schema_migrations._neironych_model_catalog_routing_v2(connection)
