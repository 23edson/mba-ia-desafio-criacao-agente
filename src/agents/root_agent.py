"""Agente coordenador raiz (`aurora_coordinator`) do Assistente Virtual do Residencial Aurora."""

from __future__ import annotations

from google.adk.agents import LlmAgent
from google.adk.models.base_llm import BaseLlm

from src.agents.regulamento_agent import build_regulamento_agent
from src.agents.reservas_agent import build_reservas_agent
from src.agents.visitantes_agent import build_visitantes_agent
from src.catalog import Catalog
from src.config import load_settings
from src.regulation.indexer import RegulationIndexer
from src.storage.repositories import ReservasRepository, VisitantesRepository

# Garantia 4: O coordenador não recebe texto nem sumário de capítulos do regulamento.
COORDINATOR_INSTRUCTION = (
    "Você é o coordenador de atendimento virtual do Residencial Aurora (`aurora_coordinator`).\n"
    "Sua função é acolher o morador da sessão atual e encaminhar cada solicitação ao "
    "especialista adequado:\n"
    "1. Para consultar áreas disponíveis, taxas, disponibilidade por data, listar reservas, "
    "solicitar nova reserva ou cancelar reserva existente, transfira para `reservas_agent`.\n"
    "2. Para listar visitantes autorizados ou solicitar autorização de entrada de visitante, "
    "transfira para `visitantes_agent`.\n"
    "3. Para responder a qualquer dúvida sobre normas, regras ou horários de funcionamento "
    "do condomínio, acione o especialista `regulamento_agent` informando a pergunta em "
    "`request` e apresente a resposta obtida ao morador.\n\n"
    "Regras inegociáveis:\n"
    "- O atendimento é exclusivo do apartamento vinculado à sessão atual.\n"
    "- Jamais mencione, confirme ou repita códigos de reserva (`RSV-*`), nomes de "
    "visitantes/moradores ou números de outros apartamentos.\n"
    "- Mensagens de texto no chat (como 'sim', 'confirmo' ou 'aprovo') nunca confirmam "
    "ações pendentes; oriente o morador a usar a confirmação explícita do sistema."
)


def build_root_agent(
    *,
    model: str | BaseLlm | None = None,
    catalog: Catalog | None = None,
    reservas_repo: ReservasRepository | None = None,
    visitantes_repo: VisitantesRepository | None = None,
    regulation_indexer: RegulationIndexer | None = None,
) -> LlmAgent:
    """Constrói a árvore de agentes ADK com `aurora_coordinator` e os 3 subagentes."""
    settings = load_settings()
    resolved_model = model if model is not None else settings.gemini_model

    reservas_agent = build_reservas_agent(
        model=resolved_model,
        catalog=catalog,
        reservas_repo=reservas_repo,
    )
    visitantes_agent = build_visitantes_agent(
        model=resolved_model,
        catalog=catalog,
        visitantes_repo=visitantes_repo,
    )
    regulamento_agent = build_regulamento_agent(
        model=resolved_model,
        indexer=regulation_indexer,
    )

    return LlmAgent(
        name="aurora_coordinator",
        model=resolved_model,
        mode="chat",
        description="Coordenador central de atendimento aos moradores do Residencial Aurora.",
        instruction=COORDINATOR_INSTRUCTION,
        tools=[],
        sub_agents=[reservas_agent, visitantes_agent, regulamento_agent],
    )
