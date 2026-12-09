from fastapi import Request

from app.core.router import Router


def get_router(request: Request) -> Router:
    return request.app.state.router
