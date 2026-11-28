"""Rotas HTTP da API do Assistente Virtual do Residencial Aurora (6 endpoints)."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request, status

from src.api.schemas import (
    ConfirmacaoRequest,
    CriarSessaoRequest,
    CriarSessaoResponse,
    EventItemSchema,
    InteracaoResponse,
    MensagemRequest,
    ReservaItemSchema,
    VisitanteItemSchema,
)
from src.services.assistant_service import AssistantService

router = APIRouter()


def get_assistant_service(request: Request) -> AssistantService:
    """Obtém a instância ativa de `AssistantService` armazenada em `app.state`."""
    service: AssistantService = request.app.state.assistant_service
    return service


ServiceDep = Annotated[AssistantService, Depends(get_assistant_service)]


@router.post(
    "/sessoes",
    status_code=status.HTTP_201_CREATED,
    response_model=CriarSessaoResponse,
)
async def criar_sessao(
    payload: CriarSessaoRequest,
    service: ServiceDep,
) -> dict[str, str]:
    """Cria uma nova sessão de atendimento vinculada ao apartamento informado."""
    return await service.create_session(payload.apartamento)


@router.post(
    "/sessoes/{session_id}/mensagens",
    status_code=status.HTTP_200_OK,
    response_model=InteracaoResponse,
)
async def enviar_mensagem(
    session_id: str,
    payload: MensagemRequest,
    service: ServiceDep,
) -> dict[str, Any]:
    """Envia uma mensagem em linguagem natural para a sessão informada."""
    return await service.send_message(session_id, payload.mensagem)


@router.post(
    "/sessoes/{session_id}/confirmacoes",
    status_code=status.HTTP_200_OK,
    response_model=InteracaoResponse,
)
async def processar_confirmacao(
    session_id: str,
    payload: ConfirmacaoRequest,
    service: ServiceDep,
) -> dict[str, Any]:
    """Aprova (`aprovado=True`) ou nega (`aprovado=False`) uma confirmação pendente."""
    return await service.resolve_confirmation(
        session_id=session_id,
        confirmation_id=payload.id,
        aprovado=payload.aprovado,
    )


@router.get(
    "/sessoes/{session_id}/eventos",
    status_code=status.HTTP_200_OK,
    response_model=list[EventItemSchema],
)
async def listar_eventos_sessao(
    session_id: str,
    service: ServiceDep,
) -> list[dict[str, Any]]:
    """Retorna os eventos cronológicos higienizados da sessão."""
    return await service.get_events(session_id)


@router.get(
    "/apartamentos/{numero}/reservas",
    status_code=status.HTTP_200_OK,
    response_model=list[ReservaItemSchema],
)
async def listar_reservas_apartamento(
    numero: str,
    service: ServiceDep,
) -> list[dict[str, str]]:
    """Retorna as reservas ativas do apartamento informado."""
    return await service.list_apartment_reservas(numero)


@router.get(
    "/apartamentos/{numero}/visitantes",
    status_code=status.HTTP_200_OK,
    response_model=list[VisitanteItemSchema],
)
async def listar_visitantes_apartamento(
    numero: str,
    service: ServiceDep,
) -> list[dict[str, str]]:
    """Retorna todos os visitantes autorizados do apartamento informado."""
    return await service.list_apartment_visitantes(numero)
