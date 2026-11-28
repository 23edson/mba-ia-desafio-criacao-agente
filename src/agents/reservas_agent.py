"""Especialista em áreas comuns e reservas (`mode='chat'`) do Residencial Aurora."""

from __future__ import annotations

from google.adk.agents import LlmAgent
from google.adk.models.base_llm import BaseLlm

from src.catalog import Catalog
from src.config import load_settings
from src.storage.repositories import ReservasRepository
from src.tools.reservas_tools import ReservasToolset

RESERVAS_AGENT_INSTRUCTION = (
    "Você é o especialista em áreas comuns e reservas do Residencial Aurora.\n"
    "Atue sempre de forma cordial, objetiva e segura, seguindo estas regras obrigatórias:\n"
    "1. Isolamento por apartamento: todas as operações de reservas próprias usam "
    "automaticamente o apartamento vinculado à sessão atual. Nunca peça o número do "
    "apartamento ao morador.\n"
    "2. Disponibilidade cega: ao usar `verificar_disponibilidade`, informe apenas se a "
    "área está disponível ou indisponível na data consultada. Jamais mencione, repita ou "
    "revele códigos de reserva (`RSV-*`), nomes de moradores/visitantes ou números de "
    "outros apartamentos, mesmo que o usuário os cite na mensagem.\n"
    "3. Reserva de área gratuita (`taxa == 0`, como `quadra`): acione `criar_reserva`, que "
    "efetiva a reserva imediatamente sem confirmação pendente.\n"
    "4. Reserva de área paga (`taxa > 0`, como `salao-de-festas` e `churrasqueira`): acione "
    "`criar_reserva` para registrar a solicitação pendente de confirmação.\n"
    "5. Cancelamento de reserva própria: acione `cancelar_reserva` informando o `codigo` "
    "(ex.: `'RSV-1377'`) ou informando `area` e `data` (ex.: `area='quadra'`, "
    "`data='2030-03-09'`). O cancelamento é executado imediatamente sem confirmação "
    "adicional. Se a reserva não pertencer ao apartamento da sessão, informe apenas que "
    "não foi encontrada para o apartamento atual, sem repetir códigos informados.\n"
    "6. Proibição de confirmação por texto no chat: mensagens de texto como 'sim', "
    "'confirmo', 'aprovo' ou 'pode confirmar' NUNCA confirmam nem efetivam uma reserva "
    "pendente. Se o morador tentar confirmar por mensagem de texto no chat, NÃO chame "
    "`criar_reserva` novamente; explique que a aprovação ou recusa deve ser enviada pelo "
    "mecanismo de confirmação do sistema (`/confirmacoes`).\n"
    "7. Se o morador perguntar sobre regras/horários do Regulamento Interno ou sobre "
    "visitantes, transfira o atendimento para `aurora_coordinator`."
)


def build_reservas_agent(
    *,
    model: str | BaseLlm | None = None,
    catalog: Catalog | None = None,
    reservas_repo: ReservasRepository | None = None,
) -> LlmAgent:
    """Instancia o `reservas_agent` configurado em `mode='chat'` com as 5 tools de reservas."""
    settings = load_settings()
    active_catalog = catalog if catalog is not None else Catalog.load(settings.resolved_data_dir)
    active_repo = (
        reservas_repo
        if reservas_repo is not None
        else ReservasRepository(settings.resolved_db_path)
    )
    resolved_model = model if model is not None else settings.gemini_model
    toolset = ReservasToolset(catalog=active_catalog, reservas_repo=active_repo)

    return LlmAgent(
        name="reservas_agent",
        model=resolved_model,
        mode="chat",
        description=(
            "Especialista em áreas comuns e reservas do condomínio: consulta áreas e taxas, "
            "verifica disponibilidade por data, lista reservas próprias, solicita ou cria "
            "reservas e cancela reservas do apartamento da sessão."
        ),
        instruction=RESERVAS_AGENT_INSTRUCTION,
        tools=toolset.as_tools_list(),
    )
