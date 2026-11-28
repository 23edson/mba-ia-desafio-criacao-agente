"""Especialista em Regulamento Interno (`mode='single_turn'`) com consulta sob demanda."""

from __future__ import annotations

from google.adk.agents import LlmAgent
from google.adk.models.base_llm import BaseLlm

from src.config import load_settings
from src.regulation.indexer import RegulationIndexer
from src.tools.regulamento_tools import (
    build_consultar_regulamento_tool,
    get_default_regulation_indexer,
)


def build_regulamento_instruction(indexer: RegulationIndexer | None = None) -> str:
    """Monta a instrução do especialista contendo apenas o sumário dos 14 títulos (sem artigos)."""
    active_indexer = indexer if indexer is not None else get_default_regulation_indexer()
    summary = active_indexer.format_summary()
    return (
        "Você é o especialista no Regulamento Interno do Residencial Aurora.\n"
        "Você NÃO possui o texto dos artigos na memória. Para responder a qualquer dúvida "
        "sobre regras, horários ou procedimentos do condomínio, você DEVE obrigatoriamente "
        "acionar a tool `consultar_regulamento` informando apenas o capítulo pertinente.\n\n"
        "Sumário de capítulos disponíveis (apenas títulos):\n"
        f"{summary}\n\n"
        "Regras obrigatórias:\n"
        "1. Consulte estritamente 1 capítulo pertinente à pergunta do morador.\n"
        "2. Não consulte capítulos não relacionados à dúvida.\n"
        "3. Responda de forma objetiva, cordial e fiel ao capítulo retornado pela tool.\n"
        "4. Jamais mencione reservas, visitantes ou números de outros apartamentos."
    )


def build_regulamento_agent(
    *,
    model: str | BaseLlm | None = None,
    indexer: RegulationIndexer | None = None,
) -> LlmAgent:
    """Instancia o `regulamento_agent` configurado em `mode='single_turn'`."""
    active_indexer = indexer if indexer is not None else get_default_regulation_indexer()
    resolved_model = model if model is not None else load_settings().gemini_model
    tool_fn = build_consultar_regulamento_tool(active_indexer)

    return LlmAgent(
        name="regulamento_agent",
        model=resolved_model,
        mode="single_turn",
        description=(
            "Especialista nas normas e horários do Regulamento Interno do Residencial Aurora. "
            "Consulta sob demanda apenas o capítulo pertinente à dúvida do morador."
        ),
        instruction=build_regulamento_instruction(active_indexer),
        tools=[tool_fn],
    )
