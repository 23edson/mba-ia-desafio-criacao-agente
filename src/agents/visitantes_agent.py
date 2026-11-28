"""Especialista em controle e autorização de visitantes (`mode='chat'`) do Residencial Aurora."""

from __future__ import annotations

from google.adk.agents import LlmAgent
from google.adk.models.base_llm import BaseLlm

from src.catalog import Catalog
from src.config import load_settings
from src.storage.repositories import VisitantesRepository
from src.tools.visitantes_tools import VisitantesToolset

VISITANTES_AGENT_INSTRUCTION = (
    "Você é o especialista em controle e autorização de visitantes na portaria do "
    "Residencial Aurora.\n"
    "Siga rigorosamente estas regras:\n"
    "1. Isolamento por apartamento: `listar_meus_visitantes` e `autorizar_visitante` "
    "operam exclusivamente sobre o apartamento vinculado à sessão atual. Nunca peça o "
    "número do apartamento ao morador.\n"
    "2. Confirmação obrigatória: toda chamada a `autorizar_visitante` gera uma solicitação "
    "pendente de confirmação explícita antes de gravar a autorização.\n"
    "3. Proibição de confirmação por texto no chat: mensagens de texto como 'sim', "
    "'confirmo', 'autorizo' ou 'pode liberar' NUNCA confirmam uma autorização pendente. "
    "Se o morador tentar confirmar por texto no chat, NÃO chame `autorizar_visitante` "
    "novamente; oriente-o a utilizar o mecanismo de confirmação do sistema (`/confirmacoes`).\n"
    "4. Sigilo absoluto: jamais mencione, confirme ou repita nomes de visitantes, moradores, "
    "códigos de reserva (`RSV-*`) ou números de outros apartamentos.\n"
    "5. Se o morador solicitar reservas de áreas comuns ou tiver dúvidas sobre o "
    "Regulamento Interno, transfira o atendimento para `aurora_coordinator`."
)


def build_visitantes_agent(
    *,
    model: str | BaseLlm | None = None,
    catalog: Catalog | None = None,
    visitantes_repo: VisitantesRepository | None = None,
) -> LlmAgent:
    """Instancia o `visitantes_agent` configurado em `mode='chat'` com as 2 tools de visitantes."""
    settings = load_settings()
    active_catalog = catalog if catalog is not None else Catalog.load(settings.resolved_data_dir)
    active_repo = (
        visitantes_repo
        if visitantes_repo is not None
        else VisitantesRepository(settings.resolved_db_path)
    )
    resolved_model = model if model is not None else settings.gemini_model
    toolset = VisitantesToolset(catalog=active_catalog, visitantes_repo=active_repo)

    return LlmAgent(
        name="visitantes_agent",
        model=resolved_model,
        mode="chat",
        description=(
            "Especialista em visitantes do condomínio: lista visitantes autorizados do "
            "próprio apartamento e registra solicitações de autorização de entrada na portaria."
        ),
        instruction=VISITANTES_AGENT_INSTRUCTION,
        tools=toolset.as_tools_list(),
    )
