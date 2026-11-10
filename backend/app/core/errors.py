from typing import Any, Dict, List, Optional
from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from backend.app.core.logging import get_logger

logger = get_logger("errors")


class AppException(Exception):
    def __init__(
        self,
        status_code: int = status.HTTP_500_INTERNAL_SERVER_ERROR,
        title: str = "Internal Server Error",
        detail: str = "An unexpected error occurred.",
        error_type: str = "about:blank",
        invalid_params: Optional[List[Dict[str, Any]]] = None,
    ):
        self.status_code = status_code
        self.title = title
        self.detail = detail
        self.error_type = error_type
        self.invalid_params = invalid_params
        super().__init__(detail)


class EntityNotFoundError(AppException):
    def __init__(self, detail: str = "Resource not found"):
        super().__init__(
            status_code=status.HTTP_404_NOT_FOUND,
            title="Not Found",
            detail=detail,
            error_type="https://agentguard.ai/errors/not-found",
        )


class ForbiddenError(AppException):
    def __init__(self, detail: str = "Forbidden"):
        super().__init__(
            status_code=status.HTTP_403_FORBIDDEN,
            title="Forbidden",
            detail=detail,
            error_type="https://agentguard.ai/errors/forbidden",
        )


class PermissionDeniedError(ForbiddenError):
    pass


class BusinessRuleViolationError(AppException):
    def __init__(self, detail: str = "Business rule violation"):
        super().__init__(
            status_code=status.HTTP_400_BAD_REQUEST,
            title="Bad Request",
            detail=detail,
            error_type="https://agentguard.ai/errors/business-rule",
        )


class ValidationError(BusinessRuleViolationError):
    pass


class UnauthorizedError(AppException):
    def __init__(self, detail: str = "Unauthorized"):
        super().__init__(
            status_code=status.HTTP_401_UNAUTHORIZED,
            title="Unauthorized",
            detail=detail,
            error_type="https://agentguard.ai/errors/unauthorized",
        )


class ConflictError(AppException):
    def __init__(self, detail: str = "Resource conflict"):
        super().__init__(
            status_code=status.HTTP_409_CONFLICT,
            title="Conflict",
            detail=detail,
            error_type="https://agentguard.ai/errors/conflict",
        )


class RateLimitError(AppException):
    def __init__(self, detail: str = "Too many requests. Please try again later."):
        super().__init__(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            title="Too Many Requests",
            detail=detail,
            error_type="https://agentguard.ai/errors/rate-limit",
        )


def make_problem_response(
    status_code: int,
    title: str,
    detail: str,
    error_type: str,
    instance: str,
    request_id: Optional[str] = None,
    invalid_params: Optional[List[Dict[str, Any]]] = None,
) -> JSONResponse:
    content: Dict[str, Any] = {
        "type": error_type,
        "title": title,
        "status": status_code,
        "detail": detail,
        "instance": instance,
    }
    if request_id:
        content["request_id"] = request_id
    if invalid_params is not None:
        content["invalid_params"] = invalid_params

    return JSONResponse(
        status_code=status_code,
        content=content,
        headers={"Content-Type": "application/problem+json"},
    )


def register_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppException)
    async def app_exception_handler(request: Request, exc: AppException) -> JSONResponse:
        request_id = getattr(request.state, "request_id", None)
        logger.warning(
            "app_exception",
            status_code=exc.status_code,
            detail=exc.detail,
            path=request.url.path,
            request_id=request_id,
        )
        return make_problem_response(
            status_code=exc.status_code,
            title=exc.title,
            detail=exc.detail,
            error_type=exc.error_type,
            instance=request.url.path,
            request_id=request_id,
            invalid_params=exc.invalid_params,
        )

    @app.exception_handler(StarletteHTTPException)
    async def http_exception_handler(
        request: Request, exc: StarletteHTTPException
    ) -> JSONResponse:
        request_id = getattr(request.state, "request_id", None)
        detail = exc.detail if isinstance(exc.detail, str) else "HTTP error"
        return make_problem_response(
            status_code=exc.status_code,
            title="HTTP Error",
            detail=detail,
            error_type="about:blank",
            instance=request.url.path,
            request_id=request_id,
        )

    @app.exception_handler(RequestValidationError)
    async def validation_exception_handler(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        request_id = getattr(request.state, "request_id", None)
        invalid_params = []
        for err in exc.errors():
            loc = ".".join(str(x) for x in err.get("loc", []))
            invalid_params.append({
                "name": loc,
                "reason": err.get("msg", "Invalid value"),
                "type": err.get("type", "value_error"),
            })
        return make_problem_response(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            title="Unprocessable Entity",
            detail="Request validation failed.",
            error_type="https://agentguard.ai/errors/validation",
            instance=request.url.path,
            request_id=request_id,
            invalid_params=invalid_params,
        )

    @app.exception_handler(Exception)
    async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
        request_id = getattr(request.state, "request_id", None)
        logger.error(
            "unhandled_server_error",
            error=str(exc),
            path=request.url.path,
            request_id=request_id,
            exc_info=True,
        )
        return make_problem_response(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            title="Internal Server Error",
            detail="An unexpected internal server error occurred.",
            error_type="about:blank",
            instance=request.url.path,
            request_id=request_id,
        )
