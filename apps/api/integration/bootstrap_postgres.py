from __future__ import annotations

import asyncio
import os
from urllib.parse import urlsplit

import asyncpg


async def main() -> None:
    migration_url = os.environ["RAG_MIGRATION_DATABASE_URL"].replace(
        "postgresql+asyncpg://", "postgresql://", 1
    )
    runtime_url = os.environ["RAG_DATABASE_URL"].replace(
        "postgresql+asyncpg://", "postgresql://", 1
    )
    runtime = urlsplit(runtime_url)
    if not runtime.username or runtime.password is None:
        raise RuntimeError("Runtime database URL must contain a role and password")

    connection = await asyncpg.connect(migration_url)
    try:
        role_exists = await connection.fetchval(
            "SELECT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = $1)", runtime.username
        )
        quoted_password = await connection.fetchval("SELECT quote_literal($1)", runtime.password)
        quoted_role = await connection.fetchval("SELECT quote_ident($1)", runtime.username)
        if role_exists:
            await connection.execute(f"ALTER ROLE {quoted_role} PASSWORD {quoted_password}")
        else:
            await connection.execute(f"CREATE ROLE {quoted_role} LOGIN PASSWORD {quoted_password}")
        await connection.execute(
            f"ALTER ROLE {quoted_role} NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOBYPASSRLS"
        )
        database_name = runtime.path.lstrip("/")
        quoted_database = await connection.fetchval("SELECT quote_ident($1)", database_name)
        await connection.execute(f"GRANT CONNECT ON DATABASE {quoted_database} TO {quoted_role}")
        await connection.execute(f"GRANT USAGE ON SCHEMA public TO {quoted_role}")
        await connection.execute(
            f"GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO {quoted_role}"
        )
        await connection.execute(
            f"GRANT USAGE, SELECT, UPDATE ON ALL SEQUENCES IN SCHEMA public TO {quoted_role}"
        )
    finally:
        await connection.close()


if __name__ == "__main__":
    asyncio.run(main())
