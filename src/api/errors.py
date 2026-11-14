"""Exceções de domínio e handlers padronizados de erro HTTP da API FastAPI."""

from __future__ import annotations

from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from src.services.assistant_service import (
    ApartmentNotFoundError,
    ConfirmationConflictError,
    SessionNotFoundDomainError,
)

SessionNotFoundError = SessionNotFoundDomainError


def register_exception_handlers(app: FastAPI) -> None:
    """Registra os handlers para o envelope `{"detail": "...", "code": "..."}`."""

    @app.exception_handler(ApartmentNotFoundError)
    async def _handle_apartment_not_found(
        request: Request,
        exc: ApartmentNotFoundError,
    ) -> JSONResponse:
        del request
        return JSONResponse(
            status_code=status.HTTP_404_NOT_FOUND,
            content={"detail": str(exc), "code": exc.code},
        )

    @app.exception_handler(SessionNotFoundDomainError)
    async def _handle_session_not_found(
        request: Request,
        exc: SessionNotFoundDomainError,
    ) -> JSONResponse:
        del request
        return JSONResponse(
            status_code=status.HTTP_404_NOT_FOUND,
            content={"detail": str(exc), "code": exc.code},
        )

    @app.exception_handler(ConfirmationConflictError)
    async def _handle_confirmation_conflict(
        request: Request,
        exc: ConfirmationConflictError,
    ) -> JSONResponse:
        del request
        return JSONResponse(
            status_code=status.HTTP_409_CONFLICT,
            content={"detail": str(exc), "code": exc.code},
        )

    @app.exception_handler(RequestValidationError)
    async def _handle_validation_error(
        request: Request,
        exc: RequestValidationError,
    ) -> JSONResponse:
        del request, exc
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            content={
                "detail": "Payload inválido ou campos obrigatórios ausentes/incorretos.",
                "code": "VALIDATION_ERROR",
            },
        )


__all__ = [
    "ApartmentNotFoundError",
    "ConfirmationConflictError",
    "SessionNotFoundDomainError",
    "SessionNotFoundError",
    "register_exception_handlers",
]
