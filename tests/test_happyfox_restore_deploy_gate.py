from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_prepare_restores_verified_legacy_dump_before_schema_bootstrap() -> None:
    source = (ROOT / "scripts" / "prepare_happyfox_production.py").read_text(
        encoding="utf-8"
    )
    main = source.split("def main() -> int:", 1)[1]

    backup = main.index("backup_legacy_database(project_dir, postgres_container)")
    restore = main.index("restore_happyfox_legacy_dump.py")
    schema = main.index(
        "ensure_happyfox_database(project_dir, postgres_container, database_name)"
    )
    runtime = main.index("write_runtime_env(runtime_path, values)")

    assert backup < restore < schema < runtime


def test_deploy_runs_database_migrations_before_bot_start() -> None:
    source = (ROOT / "scripts" / "deploy_happyfox_dedicated.sh").read_text(
        encoding="utf-8"
    )

    build = source.index('docker build')
    migration = source.index("/app/scripts/migrate_happyfox_schema.py")
    start = source.index(
        "docker compose -f compose.backend.yml up -d --no-build bot"
    )

    assert build < migration < start


def test_prestart_migration_gate_runs_registry_before_init_db() -> None:
    source = (ROOT / "scripts" / "migrate_happyfox_schema.py").read_text(
        encoding="utf-8"
    )

    migration = source.index("await run_schema_migrations()")
    initialization = source.index("await init_db()")

    assert migration < initialization
