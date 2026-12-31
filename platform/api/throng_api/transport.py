"""Transport observability and stable protocol error codes; never log request bodies."""

import json
import logging
import time
from contextlib import suppress
from contextvars import ContextVar
from uuid import UUID, uuid4

from fastapi import HTTPException, Request
from fastapi.responses import RedirectResponse

logger = logging.getLogger("throng.transport")
logger.setLevel(logging.INFO)
if not logger.handlers:
    logger.addHandler(logging.StreamHandler())
db_wait = ContextVar("transport_db_wait", default=None)


def platform_redirect(request: Request, path: str) -> RedirectResponse:
    platform = request.app.state.settings.platform_origin
    origin = str(platform).rstrip("/") if platform else ""
    return RedirectResponse(
        f"{origin}{path}", status_code=303, headers={"Cache-Control": "no-store"}
    )


class ProtocolError(HTTPException):
    def __init__(self, code, detail, status_code=409, headers=None):
        super().__init__(status_code, detail, headers=headers)
        self.code = code


class ControlBodyLimit:
    """Bound model parsing independently of raw streams with authenticated limits."""

    # Preserve the former proxy allowance for JSON, including large atomic
    # benchmark reports. Raw uploads validate their own streams.
    max_bytes = 100 * 1024 * 1024

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        remaining = self.max_bytes

        async def bounded_receive():
            nonlocal remaining
            # The router has selected the operation by the first body read.
            if getattr(scope.get("route"), "body_field", None) is None:
                return await receive()
            if remaining == self.max_bytes:
                # Reject before Uvicorn answers Expect: 100-continue. The
                # stream counter remains authoritative without a valid hint.
                with suppress(ValueError):
                    if int(dict(scope.get("headers", ())).get(b"content-length", 0)) > remaining:
                        raise HTTPException(413, "Control request body too large")
            message = await receive()
            remaining -= len(message.get("body", b""))
            if remaining < 0:
                raise HTTPException(413, "Control request body too large")
            return message

        await self.app(scope, bounded_receive, send)


class RequestLog:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        headers = dict(scope.get("headers", ()))
        try:
            request_id = str(UUID(headers.get(b"x-request-id", b"").decode("ascii")))
        except (ValueError, UnicodeError):
            request_id = str(uuid4())
        started, status = time.monotonic(), 500
        timing = [0.0, 0]
        token = db_wait.set(timing)

        async def response(message):
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
                message = {
                    **message,
                    "headers": [
                        *message.get("headers", []),
                        (b"x-request-id", request_id.encode()),
                    ],
                }
            await send(message)

        try:
            await self.app(scope, receive, response)
        finally:
            db_wait.reset(token)
            logger.info(
                json.dumps(
                    {
                        "event": "http_request",
                        "request_id": request_id,
                        "method": scope["method"],
                        # Some API paths contain capabilities. Log the matched
                        # route template, never user-provided path segments.
                        "path": getattr(scope.get("route"), "path", "<unmatched>"),
                        "status": status,
                        "duration_ms": round((time.monotonic() - started) * 1000, 3),
                        "db_wait_ms": round(timing[0] * 1000, 3),
                        "db_writes": timing[1],
                    }
                )
            )
