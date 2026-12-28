"""Refusing requests that are not from this machine.

There is no login, so the ``Host`` check stops a page that resolves its own name
to this machine, and the ``Origin`` check stops another site changing data.
"""

from __future__ import annotations

import re
from collections.abc import Collection

from fastapi.responses import JSONResponse
from rn_forge.web import (
    PROBLEM_MEDIA_TYPE,
    BadRequest,
    PermissionDenied,
    ProblemRegistry,
    render_problem,
)
from starlette.datastructures import Headers
from starlette.types import ASGIApp, Receive, Scope, Send

__all__ = ["LocalOnly"]

_LOOPBACK = ("localhost", "127.0.0.1", "[::1]")
_SAFE_METHODS = ("GET", "HEAD", "OPTIONS", "TRACE")


class LocalOnly:
    """ASGI middleware: loopback ``Host`` always, loopback ``Origin`` for changes."""

    def __init__(
        self,
        app: ASGIApp,
        *,
        registry: ProblemRegistry,
        extra_hosts: Collection[str] = (),
    ) -> None:
        """Allow the loopback names and *extra_hosts*, each with any port."""
        names = "|".join(map(re.escape, (*_LOOPBACK, *extra_hosts)))
        authority = rf"(?:{names})(?::\d+)?"
        self._app = app
        self._registry = registry
        self._host = re.compile(authority, re.IGNORECASE)
        self._origin = re.compile(rf"https?://{authority}", re.IGNORECASE)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        """Answer a refused request with a problem; pass any other on."""
        if scope["type"] == "http":
            refused = self._refusal(scope)
            if refused is not None:
                rendered = render_problem(
                    self._registry, refused, instance=scope["path"]
                )
                response = JSONResponse(
                    rendered.body,
                    status_code=rendered.status,
                    media_type=PROBLEM_MEDIA_TYPE,
                )
                await response(scope, receive, send)
                return
        await self._app(scope, receive, send)

    def _refusal(self, scope: Scope) -> BadRequest | PermissionDenied | None:
        headers = Headers(scope=scope)
        if not self._host.fullmatch(headers.get("host", "")):
            return BadRequest("this API answers on this machine only")
        origin = headers.get("origin")
        if (
            scope["method"] not in _SAFE_METHODS
            and origin is not None
            and not self._origin.fullmatch(origin)
        ):
            return PermissionDenied("changes are not accepted from this origin")
        return None
