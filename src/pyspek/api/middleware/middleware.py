from contextvars import ContextVar
from uuid import uuid4

from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request

_correlation_id_ctx_var: ContextVar[str] = ContextVar(
    "correlation_id", default=None)

_request_id_ctx_var: ContextVar[str] = ContextVar(
    "request_id", default=None)


def get_correlation_id() -> str:
    return _correlation_id_ctx_var.get()


def get_request_id() -> str:
    return _request_id_ctx_var.get()


class RequestContextLogMiddleware(BaseHTTPMiddleware):

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint):
        correlation_id = _correlation_id_ctx_var.set(
            request.headers.get('X-Correlation-ID', str(uuid4())))
        request_id = _request_id_ctx_var.set(
            request.headers.get('X-Request-ID', str(uuid4())))

        response = await call_next(request)
        response.headers['X-Correlation-ID'] = get_correlation_id()
        response.headers['X-Request-ID'] = get_request_id()

        _correlation_id_ctx_var.reset(correlation_id)
        _request_id_ctx_var.reset(request_id)

        return response
