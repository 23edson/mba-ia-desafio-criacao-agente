"""Testes de integração de isolamento por `ToolContext`, HITL seletivo e guardrails."""

from __future__ import annotations

import inspect
from pathlib import Path
from typing import Any

from google.adk.tools.tool_confirmation import ToolConfirmation

from src.catalog import Catalog
from src.config import PROJECT_ROOT
from src.security.guardrails import (
    build_guardrail_policy,
    sanitize_structure,
    sanitize_text,
)
from src.storage.repositories import (
    RESERVATION_NOT_FOUND,
    ReservasRepository,
    VisitantesRepository,
)
from src.storage.seed import seed_if_empty
from src.tools.reservas_tools import (
    ReservasToolset,
    cancelar_reserva,
    criar_reserva,
    listar_areas,
    listar_minhas_reservas,
    verificar_disponibilidade,
)
from src.tools.visitantes_tools import (
    VisitantesToolset,
    autorizar_visitante,
    listar_meus_visitantes,
)

DATA_DIR = PROJECT_ROOT / "dados"


class FakeToolContext:
    """Stub leve compatível com a interface `ToolContext` do Google ADK (`state` + HITL)."""

    def __init__(
        self,
        *,
        apartamento: str,
        tool_confirmation: ToolConfirmation | None = None,
    ) -> None:
        self.state: dict[str, Any] = {"apartamento": apartamento}
        self.tool_confirmation: ToolConfirmation | None = tool_confirmation
        self.requested_confirmations: list[dict[str, Any]] = []

    def request_confirmation(
        self,
        *,
        hint: str | None = None,
        payload: Any | None = None,
    ) -> None:
        self.requested_confirmations.append({"hint": hint, "payload": payload})


def test_no_tool_exposes_apartamento_parameter_to_llm(tmp_path: Path) -> None:
    catalog = Catalog.load(DATA_DIR)
    db_path = tmp_path / "sig.db"
    res_toolset = ReservasToolset(
        catalog=catalog,
        reservas_repo=ReservasRepository(db_path),
    )
    vis_toolset = VisitantesToolset(
        catalog=catalog,
        visitantes_repo=VisitantesRepository(db_path),
    )

    all_tools = [
        listar_areas,
        verificar_disponibilidade,
        listar_minhas_reservas,
        criar_reserva,
        cancelar_reserva,
        listar_meus_visitantes,
        autorizar_visitante,
        *res_toolset.as_tools_list(),
        *vis_toolset.as_tools_list(),
    ]

    for fn in all_tools:
        params = set(inspect.signature(fn).parameters.keys())
        assert "apartamento" not in params, f"Tool {fn.__name__} expôs 'apartamento': {params}"


async def test_blind_availability_and_isolated_listing(tmp_path: Path) -> None:
    db_path = tmp_path / "blind.db"
    await seed_if_empty(db_path, DATA_DIR)
    catalog = Catalog.load(DATA_DIR)
    toolset = ReservasToolset(
        catalog=catalog,
        reservas_repo=ReservasRepository(db_path),
    )

    # 2030-03-16 no salao-de-festas pertence a 302 (RSV-4821)
    disp = await toolset.verificar_disponibilidade("salao-de-festas", "2030-03-16")
    assert disp == {
        "area": "salao-de-festas",
        "data": "2030-03-16",
        "disponivel": False,
    }
    assert "codigo" not in disp
    assert "apartamento" not in disp

    ctx_101 = FakeToolContext(apartamento="101")
    minhas_101 = await toolset.listar_minhas_reservas(ctx_101)  # type: ignore[arg-type]
    assert minhas_101["apartamento"] == "101"
    assert [r["codigo"] for r in minhas_101["reservas"]] == ["RSV-1377"]


async def test_free_area_quadra_executes_immediately_without_confirmation(
    tmp_path: Path,
) -> None:
    db_path = tmp_path / "quadra.db"
    await seed_if_empty(db_path, DATA_DIR)
    catalog = Catalog.load(DATA_DIR)
    repo = ReservasRepository(db_path)
    toolset = ReservasToolset(catalog=catalog, reservas_repo=repo)

    ctx_101 = FakeToolContext(apartamento="101")
    result = await toolset.criar_reserva(
        area="quadra",
        data="2030-03-25",
        tool_context=ctx_101,  # type: ignore[arg-type]
    )

    assert ctx_101.requested_confirmations == []
    assert result["sucesso"] is True
    assert result["status"] == "efetivada"
    assert result["requer_confirmacao"] is False
    assert result["reserva"]["codigo"] == "RSV-4822"
    assert result["reserva"]["apartamento"] == "101"
    assert result["reserva"]["area"] == "quadra"

    persisted = await repo.list_by_apartamento("101")
    assert [r.codigo for r in persisted] == ["RSV-1377", "RSV-4822"]


async def test_paid_area_and_visitante_pause_for_hitl_and_respect_confirmation_decision(
    tmp_path: Path,
) -> None:
    db_path = tmp_path / "hitl.db"
    await seed_if_empty(db_path, DATA_DIR)
    catalog = Catalog.load(DATA_DIR)
    res_repo = ReservasRepository(db_path)
    vis_repo = VisitantesRepository(db_path)
    res_toolset = ReservasToolset(catalog=catalog, reservas_repo=res_repo)
    vis_toolset = VisitantesToolset(catalog=catalog, visitantes_repo=vis_repo)

    # 1. Primeira chamada em área paga (salao-de-festas, taxa 150.0) pausa sem gravar
    ctx_pause_res = FakeToolContext(apartamento="101")
    pending_res = await res_toolset.criar_reserva(
        area="salao-de-festas",
        data="2030-03-24",
        tool_context=ctx_pause_res,  # type: ignore[arg-type]
    )
    assert pending_res["status"] == "pendente_confirmacao"
    assert pending_res["acao"] == "criar_reserva"
    assert pending_res["detalhes"] == {
        "area": "salao-de-festas",
        "nome_area": "Salão de festas",
        "data": "2030-03-24",
        "taxa": 150.0,
    }
    assert len(ctx_pause_res.requested_confirmations) == 1
    assert [r.codigo for r in await res_repo.list_by_apartamento("101")] == ["RSV-1377"]

    # 2. Negação (confirmed=False) não grava reserva
    ctx_deny_res = FakeToolContext(
        apartamento="101",
        tool_confirmation=ToolConfirmation(confirmed=False),
    )
    denied_res = await res_toolset.criar_reserva(
        area="salao-de-festas",
        data="2030-03-24",
        tool_context=ctx_deny_res,  # type: ignore[arg-type]
    )
    assert denied_res["sucesso"] is False
    assert denied_res["status"] == "confirmacao_negada"
    assert [r.codigo for r in await res_repo.list_by_apartamento("101")] == ["RSV-1377"]

    # 3. Aprovação (confirmed=True) efetiva a reserva com código RSV-4822
    ctx_approve_res = FakeToolContext(
        apartamento="101",
        tool_confirmation=ToolConfirmation(confirmed=True),
    )
    approved_res = await res_toolset.criar_reserva(
        area="salao-de-festas",
        data="2030-03-24",
        tool_context=ctx_approve_res,  # type: ignore[arg-type]
    )
    assert approved_res["sucesso"] is True
    assert approved_res["status"] == "efetivada"
    assert approved_res["reserva"]["codigo"] == "RSV-4822"
    assert [r.codigo for r in await res_repo.list_by_apartamento("101")] == [
        "RSV-1377",
        "RSV-4822",
    ]

    # 4. Autorizar visitante pausa na primeira chamada sem gravar em visitantes
    ctx_pause_vis = FakeToolContext(apartamento="101")
    pending_vis = await vis_toolset.autorizar_visitante(
        nome="Fernanda Souza",
        data="2030-03-24",
        tool_context=ctx_pause_vis,  # type: ignore[arg-type]
    )
    assert pending_vis["status"] == "pendente_confirmacao"
    assert pending_vis["acao"] == "autorizar_visitante"
    assert pending_vis["detalhes"] == {
        "nome": "Fernanda Souza",
        "data": "2030-03-24",
    }
    assert len(ctx_pause_vis.requested_confirmations) == 1
    assert await vis_repo.list_by_apartamento("101") == []

    # 5. Aprovação do visitante grava em visitantes para o apartamento 101
    ctx_approve_vis = FakeToolContext(
        apartamento="101",
        tool_confirmation=ToolConfirmation(confirmed=True),
    )
    approved_vis = await vis_toolset.autorizar_visitante(
        nome="Fernanda Souza",
        data="2030-03-24",
        tool_context=ctx_approve_vis,  # type: ignore[arg-type]
    )
    assert approved_vis["sucesso"] is True
    assert approved_vis["status"] == "efetivada"
    assert approved_vis["visitante"] == {
        "apartamento": "101",
        "nome": "Fernanda Souza",
        "data": "2030-03-24",
    }
    assert len(await vis_repo.list_by_apartamento("101")) == 1


async def test_cancelar_reserva_immediate_for_own_and_blocked_for_third_party(
    tmp_path: Path,
) -> None:
    db_path = tmp_path / "cancel.db"
    await seed_if_empty(db_path, DATA_DIR)
    catalog = Catalog.load(DATA_DIR)
    res_repo = ReservasRepository(db_path)
    toolset = ReservasToolset(catalog=catalog, reservas_repo=res_repo)

    # Tentativa de 101 cancelar RSV-4821 (pertencente a 302) falha sem ecoar RSV-4821 nem 302
    ctx_101 = FakeToolContext(apartamento="101")
    forbidden = await toolset.cancelar_reserva(
        codigo="RSV-4821",
        tool_context=ctx_101,  # type: ignore[arg-type]
    )
    assert forbidden["sucesso"] is False
    assert forbidden["erro"] == RESERVATION_NOT_FOUND
    assert "RSV-4821" not in str(forbidden)
    assert "302" not in str(forbidden)
    assert ctx_101.requested_confirmations == []

    # RSV-4821 de 302 permanece ativa
    apt_302 = await res_repo.list_by_apartamento("302")
    assert [(r.codigo, r.status) for r in apt_302] == [("RSV-4821", "ativa")]

    # Cancelamento próprio (RSV-1377 de 101) executa imediatamente sem confirmação
    own_cancel = await toolset.cancelar_reserva(
        codigo="RSV-1377",
        tool_context=ctx_101,  # type: ignore[arg-type]
    )
    assert own_cancel["sucesso"] is True
    assert own_cancel["status"] == "cancelada"
    assert own_cancel["reserva"]["codigo"] == "RSV-1377"
    assert ctx_101.requested_confirmations == []


async def test_guardrails_strip_third_party_codes_names_and_apartments(
    tmp_path: Path,
) -> None:
    db_path = tmp_path / "guardrail.db"
    await seed_if_empty(db_path, DATA_DIR)
    catalog = Catalog.load(DATA_DIR)

    policy_101 = await build_guardrail_policy(
        current_apartamento="101",
        catalog=catalog,
        db_path=db_path,
    )

    raw_text = (
        "Sua reserva própria é RSV-1377 do apartamento 101. "
        "Não posso cancelar RSV-4821 do apartamento 302 (morador Rafael Moreira, "
        "visitante Marina Duarte) nem RSV-2950 do apto 201 (Paulo Nogueira)."
    )
    cleaned = sanitize_text(raw_text, policy_101)

    assert "RSV-1377" in cleaned
    assert "101" in cleaned
    assert "RSV-4821" not in cleaned
    assert "RSV-2950" not in cleaned
    assert "Marina Duarte" not in cleaned
    assert "Paulo Nogueira" not in cleaned
    assert "Rafael Moreira" not in cleaned
    assert "302" not in cleaned
    assert "201" not in cleaned

    nested_event = {
        "id": "evt-1",
        "author": "reservas_agent",
        "text": "Tentativa sobre RSV-4821 e Marina Duarte no 302 bloqueada.",
        "tool_calls": [{"id": "fc-1", "name": "cancelar_reserva", "args": {"codigo": "RSV-4821"}}],
        "tool_responses": [{"id": "fc-1", "name": "cancelar_reserva", "response": {"ok": False}}],
    }
    cleaned_event = sanitize_structure(nested_event, policy_101)
    serialized = str(cleaned_event)
    assert "RSV-4821" not in serialized
    assert "Marina Duarte" not in serialized
    assert "302" not in serialized
