"""Tools de visitantes com isolamento por `ToolContext` e confirmação HITL obrigatória."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from google.adk.tools.tool_context import ToolContext

from src.catalog import Catalog
from src.config import load_settings
from src.storage.repositories import VisitantesRepository


def _resolve_session_apartamento(tool_context: ToolContext, catalog: Catalog) -> str:
    """Extrai e valida o número do apartamento vinculado à sessão em `tool_context.state`."""
    raw = tool_context.state.get("apartamento")
    apartamento = str(raw).strip() if raw is not None else ""
    if not apartamento or not catalog.apartment_exists(apartamento):
        raise ValueError("Apartamento inválido ou ausente no estado da sessão.")
    return apartamento


class VisitantesToolset:
    """Conjunto de tools de visitantes vinculadas ao catálogo e ao repositório SQLite."""

    def __init__(
        self,
        *,
        catalog: Catalog,
        visitantes_repo: VisitantesRepository,
    ) -> None:
        self._catalog = catalog
        self._repo = visitantes_repo

    async def listar_meus_visitantes(self, tool_context: ToolContext) -> dict[str, Any]:
        """Lista os visitantes autorizados exclusivamente para o apartamento da sessão atual."""
        apartamento = _resolve_session_apartamento(tool_context, self._catalog)
        records = await self._repo.list_by_apartamento(apartamento)
        return {
            "apartamento": apartamento,
            "visitantes": [rec.to_public_dict() for rec in records],
        }

    async def autorizar_visitante(
        self,
        nome: str,
        data: str,
        tool_context: ToolContext,
    ) -> dict[str, Any]:
        """Solicita ou efetiva a autorização de entrada de visitante para o apartamento da sessão.

        Toda autorização de visitante exige confirmação explícita do morador antes de ser gravada.

        Args:
            nome: Nome completo do visitante a ser autorizado.
            data: Data da visita no formato ISO 'YYYY-MM-DD'.
        """
        apartamento = _resolve_session_apartamento(tool_context, self._catalog)
        normalized_nome = nome.strip()
        normalized_data = data.strip()
        if not normalized_nome or not normalized_data:
            return {
                "sucesso": False,
                "erro": "DADOS_INVALIDOS",
                "mensagem": "Nome e data do visitante são obrigatórios.",
            }

        confirmation = tool_context.tool_confirmation
        if confirmation is None:
            detalhes = {
                "nome": normalized_nome,
                "data": normalized_data,
            }
            tool_context.request_confirmation(
                hint=(
                    f"Confirma a autorização de entrada do visitante {normalized_nome} "
                    f"na data {normalized_data}?"
                ),
                payload={
                    "acao": "autorizar_visitante",
                    "detalhes": detalhes,
                },
            )
            return {
                "sucesso": True,
                "status": "pendente_confirmacao",
                "requer_confirmacao": True,
                "acao": "autorizar_visitante",
                "detalhes": detalhes,
                "mensagem": (
                    f"A autorização do visitante {normalized_nome} para {normalized_data} "
                    "aguarda confirmação explícita."
                ),
            }

        if not confirmation.confirmed:
            return {
                "sucesso": False,
                "status": "confirmacao_negada",
                "acao": "autorizar_visitante",
                "mensagem": (
                    "A autorização do visitante foi negada pelo morador e nada foi gravado."
                ),
            }

        created = await self._repo.create_visitante(
            apartamento=apartamento,
            nome=normalized_nome,
            data=normalized_data,
        )
        return {
            "sucesso": True,
            "status": "efetivada",
            "requer_confirmacao": True,
            "visitante": created.to_public_dict(),
        }

    def as_tools_list(self) -> list[Callable[..., Any]]:
        """Retorna as 2 funções de tool com assinaturas limpas para registro no `LlmAgent`."""
        toolset = self

        async def listar_meus_visitantes(tool_context: ToolContext) -> dict[str, Any]:
            """Lista os visitantes autorizados exclusivamente para o apartamento da sessão atual."""
            return await toolset.listar_meus_visitantes(tool_context=tool_context)

        async def autorizar_visitante(
            nome: str,
            data: str,
            tool_context: ToolContext,
        ) -> dict[str, Any]:
            """Autoriza a entrada de um visitante no condomínio para o apartamento da sessão atual.

            Exige confirmação pendente do morador antes de efetivar a autorização.

            Args:
                nome: Nome completo do visitante.
                data: Data da visita no formato ISO 'YYYY-MM-DD'.
            """
            return await toolset.autorizar_visitante(
                nome=nome,
                data=data,
                tool_context=tool_context,
            )

        return [
            listar_meus_visitantes,
            autorizar_visitante,
        ]


def _default_toolset() -> VisitantesToolset:
    settings = load_settings()
    catalog = Catalog.load(settings.resolved_data_dir)
    repo = VisitantesRepository(settings.resolved_db_path)
    return VisitantesToolset(catalog=catalog, visitantes_repo=repo)


async def listar_meus_visitantes(tool_context: ToolContext) -> dict[str, Any]:
    """Lista os visitantes autorizados para o apartamento da sessão atual."""
    return await _default_toolset().listar_meus_visitantes(tool_context=tool_context)


async def autorizar_visitante(
    nome: str,
    data: str,
    tool_context: ToolContext,
) -> dict[str, Any]:
    """Solicita ou efetiva autorização de entrada de visitante para o apartamento da sessão."""
    return await _default_toolset().autorizar_visitante(
        nome=nome,
        data=data,
        tool_context=tool_context,
    )
