from __future__ import annotations

import os
from collections.abc import AsyncGenerator
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.core.config import normalize_database_url, settings

DATABASE_URL = settings.database_url


def _to_asyncpg_url_and_connect_args(raw_url: str) -> tuple[str, dict[str, Any]]:
    """
    Convert a PostgreSQL URL to postgresql+asyncpg://, strip query params
    that asyncpg rejects (sslmode, channel_binding), and return connect_args
    with SSL enabled when required.
    """
    parts = urlsplit(raw_url)
    scheme = parts.scheme
    if scheme in {"postgres", "postgresql", "postgresql+psycopg2"}:
        scheme = "postgresql+asyncpg"

    if not scheme.startswith("postgresql+asyncpg"):
        return urlunsplit((scheme, parts.netloc, parts.path, parts.query, parts.fragment)), {}

    connect_args: dict[str, Any] = {}
    filtered_query: list[tuple[str, str]] = []
    for key, value in parse_qsl(parts.query, keep_blank_values=True):
        lower_key = key.lower()
        if lower_key == "sslmode":
            if value.lower() in {"require", "verify-ca", "verify-full"}:
                connect_args["ssl"] = "require"
            continue
        if lower_key == "channel_binding":
            continue
        filtered_query.append((key, value))

    clean_url = urlunsplit(
        (scheme, parts.netloc, parts.path, urlencode(filtered_query), parts.fragment)
    )
    return clean_url, connect_args


def get_sync_database_url(async_url: str | None = None) -> str:
    """
    Convert an async database URL to a synchronous driver URL for Alembic.
    Prefers DATABASE_URL_UNPOOLED when available and no explicit URL is passed.
    """
    raw_url = async_url
    if raw_url is None:
        unpooled = os.getenv("DATABASE_URL_UNPOOLED", "").strip()
        raw_url = normalize_database_url(unpooled) if unpooled else DATABASE_URL

    if raw_url.startswith("postgres://"):
        raw_url = "postgresql+psycopg2://" + raw_url[len("postgres://") :]
    elif raw_url.startswith("postgresql://"):
        raw_url = "postgresql+psycopg2://" + raw_url[len("postgresql://") :]
    else:
        raw_url = raw_url.replace("+asyncpg", "+psycopg2").replace("+aiosqlite", "")
    return raw_url


ASYNC_DATABASE_URL, _ASYNC_CONNECT_ARGS = _to_asyncpg_url_and_connect_args(DATABASE_URL)

engine = create_async_engine(
    ASYNC_DATABASE_URL,
    echo=False,
    pool_pre_ping=True,
    connect_args=_ASYNC_CONNECT_ARGS,
)

AsyncSessionLocal = async_sessionmaker(
    bind=engine,
    class_=AsyncSession,
    expire_on_commit=False,
)


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    async with AsyncSessionLocal() as session:
        yield session
