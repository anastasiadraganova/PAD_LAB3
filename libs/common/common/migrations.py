"""Shared Alembic runner: every service's migrations/env.py just calls `run_migrations(Base.metadata)`.

In Kubernetes the migrations run in an init container of every pod. When a Deployment has several
replicas, their init containers start at the same moment, so two `alembic upgrade head` could race
to create the same tables. A PostgreSQL advisory lock serialises them: the first pod migrates, the
others wait, then see the schema is already at `head` and exit immediately.
"""

import asyncio
import os
import zlib

from sqlalchemy import MetaData, text
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool

CONNECT_ATTEMPTS = int(os.environ.get("MIGRATION_CONNECT_ATTEMPTS", "30"))
CONNECT_DELAY_SECONDS = float(os.environ.get("MIGRATION_CONNECT_DELAY_SECONDS", "2"))


def _lock_id(url: str) -> int:
    """Stable 32-bit key per database, so different services never block each other."""
    database = url.rsplit("/", 1)[-1].split("?", 1)[0]
    return zlib.crc32(f"alembic:{database}".encode())


def run_migrations(target_metadata: MetaData) -> None:
    from alembic import context

    url = os.environ.get("DATABASE_URL") or context.config.get_main_option("sqlalchemy.url")
    if not url:
        raise RuntimeError("DATABASE_URL is not set")

    if context.is_offline_mode():
        context.configure(url=url, target_metadata=target_metadata, literal_binds=True)
        with context.begin_transaction():
            context.run_migrations()
        return

    is_postgres = url.startswith("postgresql")
    lock_id = _lock_id(url)

    def do_run(connection: Connection) -> None:
        if is_postgres:
            # Session-level lock: survives the commit below and is released when the connection
            # closes (NullPool closes it for real), even if a migration fails half-way.
            print(f"[migrate] waiting for advisory lock {lock_id}", flush=True)
            connection.execute(text("SELECT pg_advisory_lock(:id)"), {"id": lock_id})
            connection.commit()
            print("[migrate] lock acquired, upgrading schema to head", flush=True)
        context.configure(connection=connection, target_metadata=target_metadata, compare_type=True)
        with context.begin_transaction():
            context.run_migrations()
        print(f"[migrate] schema is at revision {context.get_context().get_current_revision()}", flush=True)

    async def run_async() -> None:
        engine = create_async_engine(url, poolclass=NullPool)
        try:
            for attempt in range(1, CONNECT_ATTEMPTS + 1):
                try:
                    async with engine.connect() as connection:
                        await connection.run_sync(do_run)
                    return
                except (OSError, ConnectionError) as exc:
                    # Database is not accepting connections yet (pod just started) -> wait and retry.
                    if attempt == CONNECT_ATTEMPTS:
                        raise
                    print(f"database not reachable yet ({exc!r}), retry {attempt}/{CONNECT_ATTEMPTS}", flush=True)
                    await asyncio.sleep(CONNECT_DELAY_SECONDS)
        finally:
            await engine.dispose()

    asyncio.run(run_async())
