#!/usr/bin/env python3
"""Run HappyFox schema migrations and database initialization before bot startup."""
from __future__ import annotations

import asyncio

from bot.database import init_db
from bot.schema_migrations import run_schema_migrations


async def main() -> None:
    applied = await run_schema_migrations()
    await init_db()
    versions = ",".join(str(version) for version in applied) or "already-current"
    print(f"happyfox_schema_migrations=ready applied={versions}")


if __name__ == "__main__":
    asyncio.run(main())
