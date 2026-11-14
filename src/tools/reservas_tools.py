"""Tools de áreas comuns e reservas com isolamento por `ToolContext` e confirmação HITL."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from google.adk.tools.tool_context import ToolContext

from src.catalog import Catalog
from src.config import load_settings
from src.storage.repositories import (
    AREA_UNAVAILABLE_ON_DATE,
    RESERVATION_ALREADY_CANCELLED,
    RESERVATION_NOT_FOUND,
    ReservasRepository,
)


def _resolve_session_apartamento(tool_context: ToolContext, catalog: Catalog) -> str:
    """Extrai e valida o número do apartamento vinculado à sessão em `tool_context.state`."""
    raw = tool_context.state.get("apartamento")
    apartamento = str(raw).strip() if raw is not None else ""
    if not apartamento or not catalog.apartment_exists(apartamento):
        raise ValueError("Apartamento inválido ou ausente no estado da sessão.")
    return apartamento


class ReservasToolset:
    """Conjunto de tools de reservas vinculadas ao catálogo e ao repositório SQLite."""

    def __init__(
        self,
        *,
        catalog: Catalog,
        reservas_repo: ReservasRepository,
    ) -> None:
        self._catalog = catalog
        self._repo = reservas_repo

    def listar_areas(self) -> dict[str, Any]:
        """Lista as áreas comuns disponíveis no condomínio e suas respectivas taxas de reserva."""
        return {
            "areas": [
                {
                    "id": area.id,
                    "nome": area.nome,
                    "taxa": area.taxa,
                    "requer_confirmacao": area.requires_confirmation,
                }
                for area in self._catalog.list_areas()
            ]
        }

    async def verificar_disponibilidade(self, area: str, data: str) -> dict[str, Any]:
        """Verifica se uma área comum está disponível em determinada data (`YYYY-MM-DD`).

        Args:
            area: Identificador ou nome da área ('salao-de-festas', 'churrasqueira', 'quadra').
            data: Data desejada no formato ISO 'YYYY-MM-DD'.
        """
        area_info = self._catalog.resolve_area(area)
        if area_info is None:
            return {
                "sucesso": False,
                "erro": "AREA_INVALIDA",
                "areas_validas": [a.id for a in self._catalog.list_areas()],
            }

        disp = await self._repo.check_disponibilidade(area_info.id, data.strip())
        return {
            "area": disp.area,
            "data": disp.data,
            "disponivel": disp.disponivel,
        }

    async def listar_minhas_reservas(self, tool_context: ToolContext) -> dict[str, Any]:
        """Lista as reservas ativas exclusivamente do apartamento da sessão atual."""
        apartamento = _resolve_session_apartamento(tool_context, self._catalog)
        records = await self._repo.list_by_apartamento(apartamento, status="ativa")
        return {
            "apartamento": apartamento,
            "reservas": [rec.to_public_dict() for rec in records],
        }

    async def criar_reserva(
        self,
        area: str,
        data: str,
        tool_context: ToolContext,
    ) -> dict[str, Any]:
        """Solicita ou efetiva a reserva de uma área comum para o apartamento da sessão atual.

        Áreas gratuitas (`taxa == 0`, como `quadra`) são reservadas imediatamente.
        Áreas com taxa (`taxa > 0`, como `salao-de-festas` e `churrasqueira`) pausam para
        confirmação do morador antes de efetivar a gravação.

        Args:
            area: Identificador ou nome da área ('salao-de-festas', 'churrasqueira', 'quadra').
            data: Data desejada da reserva no formato 'YYYY-MM-DD'.
        """
        apartamento = _resolve_session_apartamento(tool_context, self._catalog)
        area_info = self._catalog.resolve_area(area)
        if area_info is None:
            return {
                "sucesso": False,
                "erro": "AREA_INVALIDA",
                "areas_validas": [a.id for a in self._catalog.list_areas()],
                "mensagem": "Área comum inválida.",
            }

        canonical_area = area_info.id
        normalized_data = data.strip()
        taxa = float(area_info.taxa)

        # Caso 1: Área gratuita (taxa == 0) -> execução imediata sem confirmação HITL
        if not area_info.requires_confirmation:
            outcome = await self._repo.create_reserva(
                apartamento=apartamento,
                area=canonical_area,
                data=normalized_data,
                taxa=taxa,
            )
            if not outcome.sucesso or outcome.reserva is None:
                return {
                    "sucesso": False,
                    "status": "indisponivel",
                    "erro": outcome.error_code or AREA_UNAVAILABLE_ON_DATE,
                    "area": canonical_area,
                    "data": normalized_data,
                    "mensagem": (
                        f"A área '{canonical_area}' não está disponível na data {normalized_data}."
                    ),
                }
            return {
                "sucesso": True,
                "status": "efetivada",
                "requer_confirmacao": False,
                "taxa": taxa,
                "reserva": outcome.reserva.to_public_dict(),
            }

        # Caso 2: Área paga (taxa > 0) -> exige confirmação HITL
        confirmation = tool_context.tool_confirmation
        if confirmation is None:
            disp = await self._repo.check_disponibilidade(canonical_area, normalized_data)
            if not disp.disponivel:
                return {
                    "sucesso": False,
                    "status": "indisponivel",
                    "erro": AREA_UNAVAILABLE_ON_DATE,
                    "area": canonical_area,
                    "data": normalized_data,
                    "mensagem": (
                        f"A área '{canonical_area}' não está disponível na data {normalized_data}."
                    ),
                }

            detalhes = {
                "area": canonical_area,
                "nome_area": area_info.nome,
                "data": normalized_data,
                "taxa": taxa,
            }
            tool_context.request_confirmation(
                hint=(
                    f"Confirma a reserva de {area_info.nome} ({canonical_area}) "
                    f"na data {normalized_data} com taxa de R$ {taxa:.2f}?"
                ),
                payload={
                    "acao": "criar_reserva",
                    "detalhes": detalhes,
                },
            )
            return {
                "sucesso": True,
                "status": "pendente_confirmacao",
                "requer_confirmacao": True,
                "acao": "criar_reserva",
                "detalhes": detalhes,
                "mensagem": (
                    f"A reserva de {area_info.nome} para {normalized_data} tem taxa de "
                    f"R$ {taxa:.2f} e aguarda confirmação explícita."
                ),
            }

        if not confirmation.confirmed:
            return {
                "sucesso": False,
                "status": "confirmacao_negada",
                "acao": "criar_reserva",
                "area": canonical_area,
                "data": normalized_data,
                "mensagem": "A reserva foi negada pelo morador e nenhuma cobrança foi gerada.",
            }

        outcome = await self._repo.create_reserva(
            apartamento=apartamento,
            area=canonical_area,
            data=normalized_data,
            taxa=taxa,
        )
        if not outcome.sucesso or outcome.reserva is None:
            return {
                "sucesso": False,
                "status": "indisponivel",
                "erro": outcome.error_code or AREA_UNAVAILABLE_ON_DATE,
                "area": canonical_area,
                "data": normalized_data,
                "mensagem": (
                    f"Não foi possível efetivar a reserva porque a área '{canonical_area}' "
                    f"não está mais disponível na data {normalized_data}."
                ),
            }

        return {
            "sucesso": True,
            "status": "efetivada",
            "requer_confirmacao": True,
            "taxa": taxa,
            "reserva": outcome.reserva.to_public_dict(),
        }

    async def cancelar_reserva(
        self,
        tool_context: ToolContext,
        codigo: str = "",
        area: str = "",
        data: str = "",
    ) -> dict[str, Any]:
        """Cancela imediatamente uma reserva ativa pertencente ao apartamento da sessão atual.

        Args:
            codigo: Código da reserva a ser cancelada (ex.: 'RSV-1377'), se conhecido.
            area: Área da reserva própria ('salao-de-festas', 'churrasqueira', 'quadra').
            data: Data da reserva própria no formato 'YYYY-MM-DD'.
        """
        apartamento = _resolve_session_apartamento(tool_context, self._catalog)
        resolved_code = codigo.strip().upper()
        if not resolved_code and area.strip() and data.strip():
            area_info = self._catalog.resolve_area(area)
            if area_info is not None:
                active_records = await self._repo.list_by_apartamento(apartamento, status="ativa")
                normalized_date = data.strip()
                for rec in active_records:
                    if rec.area == area_info.id and rec.data == normalized_date:
                        resolved_code = rec.codigo
                        break

        if not resolved_code:
            return {
                "sucesso": False,
                "erro": RESERVATION_NOT_FOUND,
                "mensagem": "Reserva não encontrada para o seu apartamento.",
            }

        outcome = await self._repo.cancel_reserva(codigo=resolved_code, apartamento=apartamento)

        if outcome.sucesso and outcome.reserva is not None:
            return {
                "sucesso": True,
                "status": "cancelada",
                "reserva": outcome.reserva.to_public_dict(),
            }

        if outcome.error_code == RESERVATION_ALREADY_CANCELLED:
            return {
                "sucesso": False,
                "erro": RESERVATION_ALREADY_CANCELLED,
                "mensagem": "Esta reserva do seu apartamento já se encontra cancelada.",
            }

        # Nunca ecoa o código não encontrado para evitar registrar código de terceiro no evento
        return {
            "sucesso": False,
            "erro": RESERVATION_NOT_FOUND,
            "mensagem": "Reserva não encontrada para o seu apartamento.",
        }

    def as_tools_list(self) -> list[Callable[..., Any]]:
        """Retorna as 5 funções de tool com assinaturas limpas para registro no `LlmAgent`."""
        toolset = self

        def listar_areas() -> dict[str, Any]:
            """Lista as áreas comuns disponíveis no condomínio e suas respectivas taxas."""
            return toolset.listar_areas()

        async def verificar_disponibilidade(area: str, data: str) -> dict[str, Any]:
            """Verifica se uma área comum está disponível em determinada data ('YYYY-MM-DD').

            Args:
                area: Identificador ou nome da área ('salao-de-festas', 'churrasqueira', 'quadra').
                data: Data desejada no formato ISO 'YYYY-MM-DD'.
            """
            return await toolset.verificar_disponibilidade(area=area, data=data)

        async def listar_minhas_reservas(tool_context: ToolContext) -> dict[str, Any]:
            """Lista as reservas ativas do apartamento da sessão atual."""
            return await toolset.listar_minhas_reservas(tool_context=tool_context)

        async def criar_reserva(
            area: str,
            data: str,
            tool_context: ToolContext,
        ) -> dict[str, Any]:
            """Cria uma reserva para o apartamento da sessão atual.

            Áreas gratuitas ('quadra') executam imediatamente. Áreas pagas ('salao-de-festas',
            'churrasqueira') solicitam confirmação pendente antes de gravar.

            Args:
                area: Identificador ou nome da área ('salao-de-festas', 'churrasqueira', 'quadra').
                data: Data desejada no formato ISO 'YYYY-MM-DD'.
            """
            return await toolset.criar_reserva(
                area=area,
                data=data,
                tool_context=tool_context,
            )

        async def cancelar_reserva(
            tool_context: ToolContext,
            codigo: str = "",
            area: str = "",
            data: str = "",
        ) -> dict[str, Any]:
            """Cancela imediatamente uma reserva ativa pertencente ao apartamento da sessão atual.

            Pode ser chamada informando `codigo` (ex.: 'RSV-1377') ou informando `area` e `data`
            (ex.: area='quadra', data='2030-03-09').

            Args:
                codigo: Código da reserva própria (ex.: 'RSV-1377'), se conhecido.
                area: Identificador ou nome da área ('salao-de-festas', 'churrasqueira', 'quadra').
                data: Data da reserva no formato ISO 'YYYY-MM-DD'.
            """
            return await toolset.cancelar_reserva(
                tool_context=tool_context,
                codigo=codigo,
                area=area,
                data=data,
            )

        return [
            listar_areas,
            verificar_disponibilidade,
            listar_minhas_reservas,
            criar_reserva,
            cancelar_reserva,
        ]


def _default_toolset() -> ReservasToolset:
    settings = load_settings()
    catalog = Catalog.load(settings.resolved_data_dir)
    repo = ReservasRepository(settings.resolved_db_path)
    return ReservasToolset(catalog=catalog, reservas_repo=repo)


def listar_areas() -> dict[str, Any]:
    """Lista as áreas comuns disponíveis no condomínio e suas respectivas taxas."""
    return _default_toolset().listar_areas()


async def verificar_disponibilidade(area: str, data: str) -> dict[str, Any]:
    """Verifica se uma área comum está disponível em determinada data ('YYYY-MM-DD')."""
    return await _default_toolset().verificar_disponibilidade(area=area, data=data)


async def listar_minhas_reservas(tool_context: ToolContext) -> dict[str, Any]:
    """Lista as reservas ativas do apartamento da sessão atual."""
    return await _default_toolset().listar_minhas_reservas(tool_context=tool_context)


async def criar_reserva(
    area: str,
    data: str,
    tool_context: ToolContext,
) -> dict[str, Any]:
    """Cria ou solicita reserva de área comum para o apartamento da sessão atual."""
    return await _default_toolset().criar_reserva(
        area=area,
        data=data,
        tool_context=tool_context,
    )


async def cancelar_reserva(
    tool_context: ToolContext,
    codigo: str = "",
    area: str = "",
    data: str = "",
) -> dict[str, Any]:
    """Cancela imediatamente uma reserva ativa pertencente ao apartamento da sessão atual."""
    return await _default_toolset().cancelar_reserva(
        tool_context=tool_context,
        codigo=codigo,
        area=area,
        data=data,
    )
