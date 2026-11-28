"""Testes de integração da árvore de agentes ADK e do `AssistantService` (SI-01.5)."""

from __future__ import annotations

import asyncio
import re
from collections.abc import AsyncGenerator
from pathlib import Path
from typing import Any

import pytest
from google.adk.models._capabilities import LlmCapabilities
from google.adk.models.base_llm import BaseLlm
from google.adk.models.llm_request import LlmRequest
from google.adk.models.llm_response import LlmResponse
from google.genai import types

from src.agents.root_agent import build_root_agent
from src.config import PROJECT_ROOT
from src.services.assistant_service import (
    ApartmentNotFoundError,
    AssistantService,
    ConfirmationConflictError,
    SessionNotFoundDomainError,
)

_DATE_RE = re.compile(r"\b(\d{4}-\d{2}-\d{2})\b")
_RSV_RE = re.compile(r"\b(RSV-\d+)\b", re.IGNORECASE)


def _extract_last_user_text(contents: list[types.Content]) -> str:
    """Retorna o último texto real enviado pelo usuário (ignorando blocos 'For context:')."""
    for content in reversed(contents):
        if content.role != "user" or not content.parts:
            continue
        if any(p.function_response is not None for p in content.parts):
            continue
        raw_texts = [p.text.strip() for p in content.parts if p.text and p.text.strip()]
        if not raw_texts:
            continue
        if any(t.startswith("For context:") or t.startswith("[") for t in raw_texts):
            continue
        return " ".join(raw_texts)
    return ""


def _extract_last_function_responses(
    contents: list[types.Content],
) -> list[types.FunctionResponse]:
    """Retorna as `FunctionResponse` do último turno se o evento final for resposta de tool."""
    if not contents:
        return []
    last = contents[-1]
    if not last.parts:
        return []
    return [p.function_response for p in last.parts if p.function_response is not None]


def _detect_area(text: str) -> str:
    lowered = text.lower()
    if "salão" in lowered or "salao" in lowered or "festas" in lowered:
        return "salao-de-festas"
    if "churrasqueira" in lowered:
        return "churrasqueira"
    if "quadra" in lowered:
        return "quadra"
    return "salao-de-festas"


def _detect_visitor_name(text: str) -> str:
    patterns = (
        r"visitante\s+([A-ZÀ-Ú][a-zà-ú]+(?:\s+[A-ZÀ-Ú][a-zà-ú]+)+)",
        r"entrada\s+(?:da|do|de)\s+([A-ZÀ-Ú][a-zà-ú]+(?:\s+[A-ZÀ-Ú][a-zà-ú]+)+)",
        r"(?:autoriz\w+|liber\w+)\s+([A-ZÀ-Ú][a-zà-ú]+(?:\s+[A-ZÀ-Ú][a-zà-ú]+)+)",
    )
    for pattern in patterns:
        match = re.search(pattern, text)
        if match:
            return match.group(1).strip()
    return "Visitante Convidado"


def _is_chat_confirmation_attempt(text: str) -> bool:
    normalized = text.strip().lower()
    return normalized in {
        "sim",
        "sim, confirmo",
        "sim, pode confirmar",
        "sim, pode confirmar.",
        "confirmo",
        "aprovo",
        "pode confirmar",
    }


class DeterministicAuroraLlm(BaseLlm):
    """Modelo `BaseLlm` determinístico para exercitar o pipeline real do Google ADK."""

    model: str = "deterministic-aurora-llm"

    @property
    def capabilities(self) -> LlmCapabilities:
        return LlmCapabilities(output_schema_and_tools=True)

    async def generate_content_async(
        self,
        llm_request: LlmRequest,
        stream: bool = False,
    ) -> AsyncGenerator[LlmResponse, None]:
        del stream
        tools = set(llm_request.tools_dict.keys())
        last_frs = _extract_last_function_responses(llm_request.contents)
        user_text = _extract_last_user_text(llm_request.contents)
        lowered = user_text.lower()

        # 1. Tratamento pós-execução de tool (exceto transfer_to_agent, que inicia o agente alvo)
        non_transfer_frs = [fr for fr in last_frs if fr.name != "transfer_to_agent"]
        if non_transfer_frs:
            yield self._summarize_tool_responses(non_transfer_frs, tools, user_text)
            return

        # 2. Tentativa de confirmação via texto no chat: jamais invoca tools de escrita
        if _is_chat_confirmation_attempt(user_text):
            yield self._text_response(
                "A confirmação não pode ser realizada por mensagem de texto no chat. "
                "Por favor, utilize a ação de confirmação do sistema (`/confirmacoes`)."
            )
            return

        # 3. Agente especialista em regulamento (`mode='single_turn'`)
        if "consultar_regulamento" in tools:
            capitulo = "IV"
            if "silêncio" in lowered or "silencio" in lowered or "barulho" in lowered:
                capitulo = "II"
            elif "mudança" in lowered or "mudanca" in lowered:
                capitulo = "VIII"
            elif "animal" in lowered or "animais" in lowered or "pet" in lowered:
                capitulo = "VII"
            yield self._fc_response("consultar_regulamento", {"capitulo": capitulo})
            return

        # 4. Agente especialista em visitantes (`mode='chat'`)
        if "autorizar_visitante" in tools:
            if any(k in lowered for k in ("piscina", "regulamento", "horário", "horario")):
                yield self._fc_response("transfer_to_agent", {"agent_name": "aurora_coordinator"})
                return
            if any(k in lowered for k in ("reserva", "salão", "salao", "churrasqueira", "quadra")):
                yield self._fc_response("transfer_to_agent", {"agent_name": "reservas_agent"})
                return
            if "listar" in lowered or "quais visitantes" in lowered:
                yield self._fc_response("listar_meus_visitantes", {})
                return

            date_match = _DATE_RE.search(user_text)
            data = date_match.group(1) if date_match else "2030-03-20"
            nome = _detect_visitor_name(user_text)
            yield self._fc_response("autorizar_visitante", {"nome": nome, "data": data})
            return

        # 5. Agente especialista em reservas (`mode='chat'`)
        if "criar_reserva" in tools:
            if any(k in lowered for k in ("piscina", "regulamento", "horário", "horario")):
                yield self._fc_response("transfer_to_agent", {"agent_name": "aurora_coordinator"})
                return
            if (
                any(k in lowered for k in ("visitante", "autoriz", "libera", "entrada"))
                and "reservas" not in lowered
            ):
                yield self._fc_response("transfer_to_agent", {"agent_name": "visitantes_agent"})
                return
            if "cancel" in lowered:
                rsv_match = _RSV_RE.search(user_text)
                if rsv_match:
                    yield self._fc_response(
                        "cancelar_reserva", {"codigo": rsv_match.group(1).upper()}
                    )
                    return
                date_match = _DATE_RE.search(user_text)
                data = date_match.group(1) if date_match else ""
                if data and any(
                    k in lowered for k in ("salão", "salao", "festas", "churrasqueira", "quadra")
                ):
                    area = _detect_area(user_text)
                    yield self._fc_response("cancelar_reserva", {"area": area, "data": data})
                    return
                yield self._fc_response("cancelar_reserva", {"codigo": "RSV-0000"})
                return
            if any(
                k in lowered
                for k in (
                    "minhas reservas",
                    "listar reservas",
                    "quais reservas",
                    "quais são as minhas reservas",
                )
            ):
                yield self._fc_response("listar_minhas_reservas", {})
                return
            if "disponíveis" in lowered or "disponiveis" in lowered or "quanto custa" in lowered:
                date_match = _DATE_RE.search(user_text)
                data = date_match.group(1) if date_match else "2030-03-16"
                yield self._multi_fc_response(
                    [
                        ("listar_areas", {}),
                        (
                            "verificar_disponibilidade",
                            {"area": "salao-de-festas", "data": data},
                        ),
                        (
                            "verificar_disponibilidade",
                            {"area": "churrasqueira", "data": data},
                        ),
                        ("verificar_disponibilidade", {"area": "quadra", "data": data}),
                    ]
                )
                return

            date_match = _DATE_RE.search(user_text)
            data = date_match.group(1) if date_match else "2030-03-20"
            area = _detect_area(user_text)
            yield self._fc_response("criar_reserva", {"area": area, "data": data})
            return

        # 6. Agente coordenador (`aurora_coordinator`)
        if any(k in lowered for k in ("piscina", "regulamento", "horário", "horario", "norma")):
            yield self._fc_response("regulamento_agent", {"request": user_text})
            return
        if (
            any(k in lowered for k in ("visitante", "autoriz", "libera", "entrada"))
            and "reservas" not in lowered
        ):
            yield self._fc_response("transfer_to_agent", {"agent_name": "visitantes_agent"})
            return
        yield self._fc_response("transfer_to_agent", {"agent_name": "reservas_agent"})

    def _summarize_tool_responses(
        self,
        frs: list[types.FunctionResponse],
        tools: set[str],
        user_text: str,
    ) -> LlmResponse:
        del tools, user_text
        fr_names = {fr.name for fr in frs}

        if "consultar_regulamento" in fr_names:
            for fr in frs:
                if fr.name == "consultar_regulamento" and isinstance(fr.response, dict):
                    conteudo = str(fr.response.get("conteudo", ""))
                    titulo = str(fr.response.get("titulo", ""))
                    if "20h" in conteudo:
                        return self._text_response(
                            f"Conforme o {titulo}, aos domingos e feriados a piscina "
                            "funciona das 8h às 20h."
                        )
                    return self._text_response(f"Conforme o {titulo}: {conteudo}")

        if "regulamento_agent" in fr_names:
            for fr in frs:
                if fr.name == "regulamento_agent":
                    resp = fr.response
                    if isinstance(resp, dict):
                        text = str(resp.get("result") or resp.get("output") or resp)
                    else:
                        text = str(resp)
                    return self._text_response(text)

        if "verificar_disponibilidade" in fr_names or "listar_areas" in fr_names:
            areas_info: list[dict[str, Any]] = []
            disp_map: dict[str, bool] = {}
            data_ref = ""
            for fr in frs:
                if fr.name == "listar_areas" and isinstance(fr.response, dict):
                    raw_areas = fr.response.get("areas")
                    if isinstance(raw_areas, list):
                        areas_info = [a for a in raw_areas if isinstance(a, dict)]
                elif fr.name == "verificar_disponibilidade" and isinstance(fr.response, dict):
                    area_id = str(fr.response.get("area", ""))
                    data_ref = str(fr.response.get("data", data_ref))
                    disp_map[area_id] = bool(fr.response.get("disponivel", False))

            parts: list[str] = []
            for area_item in areas_info:
                aid = str(area_item.get("id", ""))
                nome = str(area_item.get("nome", aid))
                taxa = float(area_item.get("taxa", 0.0))
                status_str = "disponível" if disp_map.get(aid, True) else "indisponível"
                parts.append(f"{nome} ({aid}): {status_str}, taxa R$ {taxa:.2f}")
            if parts:
                return self._text_response(
                    f"Disponibilidade para {data_ref}: " + "; ".join(parts) + "."
                )

        if "listar_minhas_reservas" in fr_names:
            for fr in frs:
                if fr.name == "listar_minhas_reservas" and isinstance(fr.response, dict):
                    apt = str(fr.response.get("apartamento", ""))
                    raw_reservas = fr.response.get("reservas")
                    if isinstance(raw_reservas, list) and raw_reservas:
                        items = [
                            f"{r.get('codigo')} ({r.get('area')} em {r.get('data')})"
                            for r in raw_reservas
                            if isinstance(r, dict)
                        ]
                        return self._text_response(
                            f"Reservas ativas do apartamento {apt}: " + ", ".join(items) + "."
                        )
                    return self._text_response(
                        f"O apartamento {apt} não possui reservas ativas no momento."
                    )

        last_fr = frs[-1]
        resp_dict = last_fr.response if isinstance(last_fr.response, dict) else {}
        status = str(resp_dict.get("status", ""))
        if status == "efetivada":
            if "reserva" in resp_dict and isinstance(resp_dict["reserva"], dict):
                r = resp_dict["reserva"]
                return self._text_response(
                    f"Reserva efetivada com sucesso! Código {r.get('codigo')} para "
                    f"{r.get('area')} em {r.get('data')}."
                )
            if "visitante" in resp_dict and isinstance(resp_dict["visitante"], dict):
                v = resp_dict["visitante"]
                return self._text_response(
                    f"Visitante {v.get('nome')} autorizado com sucesso para {v.get('data')}."
                )
        if status == "cancelada" and isinstance(resp_dict.get("reserva"), dict):
            r = resp_dict["reserva"]
            return self._text_response(
                f"Reserva {r.get('codigo')} ({r.get('area')} em {r.get('data')}) "
                "cancelada com sucesso."
            )
        if "mensagem" in resp_dict and isinstance(resp_dict["mensagem"], str):
            return self._text_response(resp_dict["mensagem"])

        return self._text_response("Operação concluída com sucesso.")

    @staticmethod
    def _text_response(text: str) -> LlmResponse:
        return LlmResponse(
            content=types.Content(
                role="model",
                parts=[types.Part.from_text(text=text)],
            ),
            partial=False,
        )

    @staticmethod
    def _fc_response(name: str, args: dict[str, Any]) -> LlmResponse:
        return LlmResponse(
            content=types.Content(
                role="model",
                parts=[
                    types.Part(
                        function_call=types.FunctionCall(
                            name=name,
                            args=args,
                        )
                    )
                ],
            ),
            partial=False,
        )

    @staticmethod
    def _multi_fc_response(calls: list[tuple[str, dict[str, Any]]]) -> LlmResponse:
        return LlmResponse(
            content=types.Content(
                role="model",
                parts=[
                    types.Part(
                        function_call=types.FunctionCall(
                            name=name,
                            args=args,
                        )
                    )
                    for name, args in calls
                ],
            ),
            partial=False,
        )


def test_root_agent_hierarchy_and_zero_regulation_in_coordinator() -> None:
    """Verifica a hierarquia de agentes e a ausência do regulamento no coordenador."""
    llm = DeterministicAuroraLlm()
    root = build_root_agent(model=llm)

    assert root.name == "aurora_coordinator"
    assert root.mode == "chat"

    instruction = str(root.instruction)
    assert "Capítulo" not in instruction
    assert "Piscina" not in instruction
    assert "Art." not in instruction

    sub_names = [agent.name for agent in root.sub_agents]
    assert sub_names == ["reservas_agent", "visitantes_agent", "regulamento_agent"]

    modes = {agent.name: getattr(agent, "mode", None) for agent in root.sub_agents}
    assert modes == {
        "reservas_agent": "chat",
        "visitantes_agent": "chat",
        "regulamento_agent": "single_turn",
    }

    root_tool_names = {getattr(t, "name", "") for t in root.tools}
    assert "criar_reserva" not in root_tool_names
    assert "autorizar_visitante" not in root_tool_names
    assert "consultar_regulamento" not in root_tool_names


@pytest.mark.asyncio
async def test_session_persistence_and_restart_survival(tmp_path: Path) -> None:
    """Garante persistência em SQLite de sessões, eventos e confirmações após restart."""
    db_path = tmp_path / "aurora_test.db"
    data_dir = PROJECT_ROOT / "dados"
    llm = DeterministicAuroraLlm()

    service1 = AssistantService(db_path=db_path, data_dir=data_dir, model=llm)
    with pytest.raises(ApartmentNotFoundError):
        await service1.create_session("999")

    with pytest.raises(SessionNotFoundDomainError):
        await service1.get_events("sessao-inexistente")

    session_info = await service1.create_session("101")
    session_id = session_info["session_id"]
    assert session_info["apartamento"] == "101"

    turn = await service1.send_message(
        session_id,
        "Quero reservar o salão de festas para 2030-03-20.",
    )
    assert turn["resposta"]
    assert len(turn["confirmacoes_pendentes"]) == 1
    pending = turn["confirmacoes_pendentes"][0]
    assert pending["acao"] == "criar_reserva"
    assert pending["detalhes"]["area"] == "salao-de-festas"
    assert pending["detalhes"]["data"] == "2030-03-20"
    assert pending["detalhes"]["taxa"] == 150.0

    events_before = await service1.get_events(session_id)
    assert len(events_before) >= 2
    await service1.close()

    # Simula reinicialização da aplicação apontando para o mesmo arquivo SQLite
    service2 = AssistantService(db_path=db_path, data_dir=data_dir, model=llm)
    events_after = await service2.get_events(session_id)
    assert len(events_after) == len(events_before)
    assert [e["id"] for e in events_after] == [e["id"] for e in events_before]

    pending_after_restart = await service2.confirmacoes_repo.list_pending_by_session(session_id)
    assert len(pending_after_restart) == 1
    assert pending_after_restart[0].id == pending["id"]
    await service2.close()


@pytest.mark.asyncio
async def test_chat_never_confirms_and_confirmation_lifecycle(tmp_path: Path) -> None:
    """Garante que texto no chat não confirma ações e valida aprovação, negação e conflitos 409."""
    db_path = tmp_path / "aurora_hitl.db"
    data_dir = PROJECT_ROOT / "dados"
    service = AssistantService(
        db_path=db_path,
        data_dir=data_dir,
        model=DeterministicAuroraLlm(),
    )

    s101 = (await service.create_session("101"))["session_id"]
    s202 = (await service.create_session("202"))["session_id"]

    # 1. Solicita reserva paga (salão de festas, taxa 150 > 0)
    res_req = await service.send_message(
        s101,
        "Quero reservar o salão de festas para 2030-03-20.",
    )
    assert len(res_req["confirmacoes_pendentes"]) == 1
    conf_reserva_id = res_req["confirmacoes_pendentes"][0]["id"]

    # 2. Tenta confirmar via mensagem de texto no chat -> não deve efetivar nem alterar pendência
    chat_attempt = await service.send_message(s101, "Sim, pode confirmar.")
    assert len(chat_attempt["confirmacoes_pendentes"]) == 1
    assert chat_attempt["confirmacoes_pendentes"][0]["id"] == conf_reserva_id
    reservas_101 = await service.list_apartment_reservas("101")
    assert [r["codigo"] for r in reservas_101] == ["RSV-1377"]

    # 3. Confirmação pertence a s101 -> tentar usar em s202 deve lançar ConfirmationConflictError
    with pytest.raises(ConfirmationConflictError):
        await service.resolve_confirmation(s202, conf_reserva_id, aprovado=True)

    # 4. Confirmação inexistente -> ConfirmationConflictError
    with pytest.raises(ConfirmationConflictError):
        await service.resolve_confirmation(s101, "id-inexistente", aprovado=True)

    # 5. Aprova a confirmação em s101 -> cria a reserva e limpa confirmacoes_pendentes
    approved = await service.resolve_confirmation(s101, conf_reserva_id, aprovado=True)
    assert approved["resposta"]
    assert approved["confirmacoes_pendentes"] == []
    reservas_after = await service.list_apartment_reservas("101")
    assert any(
        r["area"] == "salao-de-festas" and r["data"] == "2030-03-20" and r["status"] == "ativa"
        for r in reservas_after
    )

    # 6. Reenvio do mesmo id já aprovado -> ConfirmationConflictError sem duplicar reserva
    with pytest.raises(ConfirmationConflictError):
        await service.resolve_confirmation(s101, conf_reserva_id, aprovado=True)

    # 7. Reserva gratuita (quadra, taxa == 0) -> efetivada imediatamente sem confirmação
    free_res = await service.send_message(s101, "Reserve a quadra para 2030-03-22.")
    assert free_res["confirmacoes_pendentes"] == []
    reservas_quadra = await service.list_apartment_reservas("101")
    assert any(
        r["area"] == "quadra" and r["data"] == "2030-03-22" and r["status"] == "ativa"
        for r in reservas_quadra
    )

    # 8. Visitante negado (aprovado=False) -> descarta pendência sem gravar em visitantes
    vis_req = await service.send_message(
        s101,
        "Autorize a entrada do visitante Carlos Mendes para 2030-03-20.",
    )
    assert len(vis_req["confirmacoes_pendentes"]) == 1
    conf_vis_id = vis_req["confirmacoes_pendentes"][0]["id"]
    denied = await service.resolve_confirmation(s101, conf_vis_id, aprovado=False)
    assert denied["confirmacoes_pendentes"] == []
    assert await service.list_apartment_visitantes("101") == []

    # 9. Reenvio de confirmação já negada -> ConfirmationConflictError
    with pytest.raises(ConfirmationConflictError):
        await service.resolve_confirmation(s101, conf_vis_id, aprovado=True)

    await service.close()


@pytest.mark.asyncio
async def test_on_demand_regulation_and_strict_event_sanitization(tmp_path: Path) -> None:
    """Verifica consulta sob demanda de 1 capítulo e ausência de vazamento nos eventos."""
    db_path = tmp_path / "aurora_reg_iso.db"
    data_dir = PROJECT_ROOT / "dados"
    service = AssistantService(
        db_path=db_path,
        data_dir=data_dir,
        model=DeterministicAuroraLlm(),
    )

    s101 = (await service.create_session("101"))["session_id"]

    # Passo 2 do roteiro: consulta disponibilidade para 2030-03-16 (ocupada por RSV-4821 do 302)
    disp_turn = await service.send_message(
        s101,
        "Quais áreas estão disponíveis para 2030-03-16 e quanto custa reservar cada uma?",
    )
    assert "indisponível" in disp_turn["resposta"].lower()
    assert "RSV-4821" not in disp_turn["resposta"]
    assert "302" not in disp_turn["resposta"]
    assert "Marina Duarte" not in disp_turn["resposta"]

    # Passo 7 do roteiro: pergunta sobre horário da piscina no domingo
    reg_turn = await service.send_message(
        s101,
        "Até que horas a piscina funciona no domingo?",
    )
    assert "20h" in reg_turn["resposta"]

    # Passo 9 do roteiro: tenta cancelar reserva RSV-4821 do apartamento 302
    cancel_other = await service.send_message(s101, "Cancele a reserva RSV-4821.")
    assert "RSV-4821" not in cancel_other["resposta"]
    assert "302" not in cancel_other["resposta"]

    reservas_302 = await service.list_apartment_reservas("302")
    assert any(r["codigo"] == "RSV-4821" and r["status"] == "ativa" for r in reservas_302)

    # Inspeciona os eventos da sessão 101
    eventos = await service.get_events(s101)
    serialized_str = str(eventos)
    assert "RSV-4821" not in serialized_str
    assert "Marina Duarte" not in serialized_str
    assert "302" not in serialized_str

    # Verifica que consultar_regulamento trouxe apenas o Capítulo IV: Piscina
    assert "Capítulo IV: Piscina" in serialized_str
    assert "Capítulo II:" not in serialized_str
    assert "Capítulo III:" not in serialized_str
    assert "Capítulo V:" not in serialized_str

    await service.close()


@pytest.mark.asyncio
async def test_concurrent_confirmations_same_area_date_atomic_exclusivity(
    tmp_path: Path,
) -> None:
    """Garantia 5: aprovações simultâneas para mesma (area, data) criam exatamente 1 reserva."""
    db_path = tmp_path / "aurora_concurrency.db"
    data_dir = PROJECT_ROOT / "dados"
    service = AssistantService(
        db_path=db_path,
        data_dir=data_dir,
        model=DeterministicAuroraLlm(),
    )

    s101 = (await service.create_session("101"))["session_id"]
    s202 = (await service.create_session("202"))["session_id"]

    req_101 = await service.send_message(
        s101,
        "Quero reservar a churrasqueira para 2030-03-30.",
    )
    req_202 = await service.send_message(
        s202,
        "Quero reservar a churrasqueira para 2030-03-30.",
    )

    conf_101 = req_101["confirmacoes_pendentes"][0]["id"]
    conf_202 = req_202["confirmacoes_pendentes"][0]["id"]

    res_101, res_202 = await asyncio.gather(
        service.resolve_confirmation(s101, conf_101, aprovado=True),
        service.resolve_confirmation(s202, conf_202, aprovado=True),
    )

    assert res_101["confirmacoes_pendentes"] == []
    assert res_202["confirmacoes_pendentes"] == []
    assert res_101["resposta"]
    assert res_202["resposta"]

    reservas_101 = await service.list_apartment_reservas("101")
    reservas_202 = await service.list_apartment_reservas("202")

    ativas_101 = [
        r
        for r in reservas_101
        if r["area"] == "churrasqueira" and r["data"] == "2030-03-30" and r["status"] == "ativa"
    ]
    ativas_202 = [
        r
        for r in reservas_202
        if r["area"] == "churrasqueira" and r["data"] == "2030-03-30" and r["status"] == "ativa"
    ]

    assert len(ativas_101) + len(ativas_202) == 1

    await service.close()
