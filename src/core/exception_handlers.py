from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from src.core.exceptions import AppBaseException
from src.core.logger import AppLogger

logger = AppLogger.get(__name__)


class ExceptionHandlerRegistry:

    @staticmethod
    def register(app: FastAPI) -> None:
        app.add_exception_handler(AppBaseException, ExceptionHandlerRegistry._app_exception_handler)
        app.add_exception_handler(RequestValidationError, ExceptionHandlerRegistry._validation_exception_handler)
        app.add_exception_handler(Exception, ExceptionHandlerRegistry._unhandled_exception_handler)

    @staticmethod
    def _app_exception_handler(request: Request, exc: AppBaseException) -> JSONResponse:
        logger.error(
            "Handled application exception",
            extra={
                "error_code": exc.error_code,
                "detail": exc.detail,
                "path": request.url.path,
                "method": request.method,
            },
        )
        return JSONResponse(
            status_code=exc.status_code,
            content={
                "detail": exc.detail,
                "error_code": exc.error_code,
                "request_id": request.headers.get("X-Request-ID"),
            },
        )

    @staticmethod
    def _validation_exception_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
        errors = exc.errors()
        for error in errors:
            # Pydantic v2 puts the original ValueError in ctx["error"], which is not JSON-serializable.
            if "ctx" in error and "error" in error["ctx"]:
                error["ctx"]["error"] = str(error["ctx"]["error"])
        return JSONResponse(
            status_code=422,
            content={
                "detail": errors,
                "error_code": "VALIDATION_ERROR",
                "request_id": request.headers.get("X-Request-ID"),
            },
        )

    @staticmethod
    def _unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
        logger.exception(
            "Unhandled exception",
            extra={"path": request.url.path, "method": request.method},
        )
        return JSONResponse(
            status_code=500,
            content={
                "detail": "An unexpected error occurred.",
                "error_code": "INTERNAL_ERROR",
                "request_id": request.headers.get("X-Request-ID"),
            },
        )
