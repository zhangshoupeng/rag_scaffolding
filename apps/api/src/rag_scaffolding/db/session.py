from collections.abc import AsyncIterator

from sqlalchemy import event, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from rag_scaffolding.core.config import get_settings

settings = get_settings()
engine = create_async_engine(settings.database_url, pool_pre_ping=True)
SessionLocal = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)


if settings.database_url.startswith("sqlite"):

    @event.listens_for(engine.sync_engine, "connect")
    def _enable_sqlite_foreign_keys(dbapi_connection: object, _: object) -> None:
        cursor = dbapi_connection.cursor()  # type: ignore[attr-defined]
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()


async def get_session() -> AsyncIterator[AsyncSession]:
    async with SessionLocal() as session:
        try:
            yield session
        finally:
            if session.bind and session.bind.dialect.name == "postgresql":
                await session.rollback()
                await session.execute(text("RESET app.current_tenant_id"))
                await session.commit()


async def set_tenant_context(session: AsyncSession, tenant_id: str) -> None:
    if session.bind and session.bind.dialect.name == "postgresql":
        await session.execute(
            text("SELECT set_config('app.current_tenant_id', :tenant_id, false)"),
            {"tenant_id": tenant_id},
        )


async def reset_tenant_context(session: AsyncSession) -> None:
    if session.bind and session.bind.dialect.name == "postgresql":
        await session.rollback()
        await session.execute(text("RESET app.current_tenant_id"))
        await session.commit()
