import logging
import re
import time
import uuid

from starlette.datastructures import MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.observability.logging import request_id_var
from app.observability.metrics import Metrics

logger = logging.getLogger("gateway.access")

# Accept a caller-supplied ID only if it is short and harmless; otherwise make our own.
# This stops log injection through a crafted X-Request-ID header.
_VALID_ID = re.compile(r"^[A-Za-z0-9._-]{8,64}$")
_NOT_LOGGED = {"/metrics", "/health"}  # polled constantly; would drown real traffic


class ObservabilityMiddleware:
    """Request ID, HTTP metrics and the access log, as one pure-ASGI middleware."""

    def __init__(self, app: ASGIApp, metrics: Metrics) -> None:
        self.app = app
        self.metrics = metrics

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        incoming = dict(scope["headers"]).get(b"x-request-id", b"").decode("latin-1")
        request_id = incoming if _VALID_ID.match(incoming) else uuid.uuid4().hex
        token = request_id_var.set(request_id)
        started = time.perf_counter()
        status = 500

        async def send_with_id(message: Message) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
                MutableHeaders(scope=message)["X-Request-ID"] = request_id
            await send(message)

        try:
            await self.app(scope, receive, send_with_id)
        finally:
            seconds = time.perf_counter() - started
            path = scope["path"]
            route = getattr(scope.get("route"), "path", None) or "unmatched"
            if path != "/metrics":
                self.metrics.observe_http(scope["method"], route, status, seconds)
            if path not in _NOT_LOGGED:
                logger.info(
                    "request",
                    extra={
                        "method": scope["method"],
                        "path": path,  # no query string: it could carry secrets
                        "status": status,
                        "duration_ms": round(seconds * 1000, 1),
                    },
                )
            request_id_var.reset(token)
