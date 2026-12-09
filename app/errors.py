from fastapi import Request
from fastapi.responses import JSONResponse


class GatewayError(Exception):
    """An error returned to the client in the OpenAI error format."""

    def __init__(
        self,
        status_code: int,
        message: str,
        error_type: str = "gateway_error",
        code: str | None = None,
        attempts: list[dict[str, str]] | None = None,
        headers: dict[str, str] | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.message = message
        self.error_type = error_type
        self.code = code
        self.attempts = attempts
        self.headers = headers


async def gateway_error_handler(_: Request, exc: GatewayError) -> JSONResponse:
    body: dict[str, object] = {
        "message": exc.message,
        "type": exc.error_type,
        "code": exc.code,
    }
    if exc.attempts is not None:
        body["attempts"] = exc.attempts
    return JSONResponse(status_code=exc.status_code, content={"error": body}, headers=exc.headers)
