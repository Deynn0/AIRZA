from sqlalchemy.ext.asyncio import(
  create_async_engine,
  async_sessionmaker,
  AsyncSession
)

from collections.abc import AsyncGenerator

DATABASE_URL="postgresql+asyncpg://postgres:password@localhost:5432/AIRZA"

engine=create_async_engine(
  DATABASE_URL,
  echo=True,
)

AsyncSessionLocal=async_sessionmaker(
  bind=engine,
  class_=AsyncSession,
  expire_on_commit=False
)


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    async with AsyncSessionLocal() as session:
        yield session