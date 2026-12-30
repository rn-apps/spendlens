"""The ASGI application: `task api:dev` serves `app`."""

from __future__ import annotations

from collections.abc import AsyncGenerator, Collection
from contextlib import asynccontextmanager

from fastapi import FastAPI
from rn_forge.commons.startup import initialize_app
from rn_forge.fastapi import AppConfig, FastApiApp
from rn_forge.sqlalchemy import create_postgres_engine
from sqlalchemy.ext.asyncio import async_sessionmaker
from starlette.middleware import Middleware

from spendlens_api.config import Settings, load_settings
from spendlens_api.db.session import without_jit
from spendlens_api.errors import problem_registry
from spendlens_api.http import (
    accounts,
    analytics,
    imports,
    review,
    rules,
    savings,
    statements,
    tags,
    transactions,
)
from spendlens_api.http.access import LocalOnly

__all__ = ["app", "create_app"]

initialize_app("spendlens")


def create_app(
    settings: Settings,
    *,
    extra_hosts: Collection[str] = (),
    search_path: str | None = None,
) -> FastApiApp:
    """Build the application. Nothing connects until a request needs the database.

    Args:
        settings: Where the database and the file store are.
        extra_hosts: Host names to serve besides the loopback ones, for tests.
        search_path: The database schema every connection reads, for tests.
    """

    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncGenerator[None]:
        engine = without_jit(
            create_postgres_engine(settings.database_url, search_path=search_path)
        )
        application.state.settings = settings
        application.state.sessions = async_sessionmaker(engine, expire_on_commit=False)
        try:
            yield
        finally:
            await engine.dispose()

    registry = problem_registry()
    application = FastApiApp(
        # Room for the multipart framing around the largest file.
        AppConfig(
            registry=registry,
            max_body_bytes=imports.MAX_FILE_BYTES + 64 * 1024,
        ),
        routers=(
            accounts.router,
            imports.router,
            analytics.router,
            transactions.router,
            rules.router,
            review.router,
            statements.router,
            savings.router,
            tags.router,
        ),
        lifespan=lifespan,
        title="spendlens",
    )
    # Appended, so it is innermost and its refusals are logged like any other.
    application.user_middleware.append(
        Middleware(LocalOnly, registry=registry, extra_hosts=extra_hosts)
    )
    return application


app = create_app(load_settings())
