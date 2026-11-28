"""Fábrica da aplicação FastAPI e gerenciamento de ciclo de vida (`lifespan`)."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from google.adk.models.base_llm import BaseLlm

from src.api.errors import register_exception_handlers
from src.api.routes import router
from src.config import Settings, load_settings
from src.services.assistant_service import AssistantService


def create_app(
    settings: Settings | None = None,
    *,
    model: str | BaseLlm | None = None,
) -> FastAPI:
    """Cria e configura a aplicação FastAPI do Assistente Virtual do Residencial Aurora."""
    active_settings = settings if settings is not None else load_settings()
    resolved_model: str | BaseLlm = model if model is not None else active_settings.gemini_model

    service = AssistantService(
        db_path=active_settings.resolved_db_path,
        data_dir=active_settings.resolved_data_dir,
        model=resolved_model,
    )

    @asynccontextmanager
    async def lifespan(app_instance: FastAPI) -> AsyncIterator[None]:
        app_instance.state.assistant_service = service
        await service.initialize()
        try:
            yield
        finally:
            await service.close()

    fastapi_app = FastAPI(
        title="Assistente Virtual do Residencial Aurora",
        version="0.1.0",
        lifespan=lifespan,
    )
    fastapi_app.state.assistant_service = service
    register_exception_handlers(fastapi_app)
    fastapi_app.include_router(router)
    return fastapi_app


app = create_app()
