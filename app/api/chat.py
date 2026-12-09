from typing import Annotated

from fastapi import APIRouter, Depends, Response

from app.core.router import SKIPPED, AllProvidersFailed, Router
from app.dependencies import get_router
from app.errors import GatewayError
from app.providers.base import ProviderError
from app.schemas import ChatCompletionRequest, ChatCompletionResponse

router = APIRouter(prefix="/v1", tags=["chat"])


@router.post("/chat/completions", response_model=ChatCompletionResponse)
async def chat_completions(
    body: ChatCompletionRequest,
    response: Response,
    gateway_router: Annotated[Router, Depends(get_router)],
) -> ChatCompletionResponse:
    if body.stream:
        raise GatewayError(
            400, "Streaming is not supported yet.", "invalid_request_error", "stream_not_supported"
        )

    try:
        result = await gateway_router.complete(body)
    except ProviderError as exc:  # only non-retryable ones reach here: the request is bad
        raise GatewayError(
            413 if exc.status_code == 413 else 400,
            str(exc),
            "invalid_request_error",
            "rejected_by_provider",
        ) from exc
    except AllProvidersFailed as exc:
        all_skipped = all(a.outcome == SKIPPED for a in exc.attempts)
        raise GatewayError(
            503 if all_skipped else 502,
            "All providers failed or are temporarily unavailable.",
            "provider_unavailable",
            "all_providers_failed",
            attempts=[{"provider": a.provider, "outcome": a.outcome} for a in exc.attempts],
        ) from exc

    response.headers["X-Gateway-Provider"] = result.provider
    response.headers["X-Gateway-Attempts"] = str(len(result.attempts))
    return result.response
