# Assistente Virtual do Residencial Aurora

Assistente virtual multiagente para atendimento aos moradores do **Residencial Aurora**, construído com **Python 3.12+**, **Google Agent Development Kit (`google-adk===2.14.0`)**, **Gemini (`gemini-2.5-flash`)**, **FastAPI** e **SQLite (`aiosqlite`)**.

---

## Arquitetura

O sistema combina uma hierarquia de agentes do Google ADK (`LlmAgent` em `mode="chat"` e `mode="single_turn"`) com persistência transacional em um único banco SQLite (`aurora_runtime.db` por padrão, em modo `WAL` + `busy_timeout=5000`) e seis rotas HTTP REST em FastAPI.

```mermaid
flowchart TD
    HTTP["FastAPI (src/api/routes.py)"] --> SVC["AssistantService (src/services/assistant_service.py)"]
    SVC --> RUNNER["Runner + AuroraSqliteSessionService"]
    RUNNER --> ROOT["aurora_coordinator (mode='chat')\nsrc/agents/root_agent.py"]
    ROOT -->|transfer_to_agent| RES["reservas_agent (mode='chat')\nsrc/agents/reservas_agent.py"]
    ROOT -->|transfer_to_agent| VIS["visitantes_agent (mode='chat')\nsrc/agents/visitantes_agent.py"]
    ROOT -->|sub_agent mode='single_turn'| REG["regulamento_agent (mode='single_turn')\nsrc/agents/regulamento_agent.py"]
    RES --> RES_TOOLS["ReservasToolset (src/tools/reservas_tools.py)\n- listar_areas\n- verificar_disponibilidade\n- listar_minhas_reservas\n- criar_reserva\n- cancelar_reserva"]
    VIS --> VIS_TOOLS["VisitantesToolset (src/tools/visitantes_tools.py)\n- listar_meus_visitantes\n- autorizar_visitante"]
    REG --> REG_TOOL["consultar_regulamento (src/tools/regulamento_tools.py)\n+ RegulationIndexer (src/regulation/indexer.py)"]
```

### Agentes, responsabilidades, acionamento e motivo da escolha

- **Coordenador (`aurora_coordinator` em `src/agents/root_agent.py`, `build_root_agent`):**
  - *Responsabilidade:* Acolher o morador da sessão e encaminhar cada pedido ao especialista correto, sem possuir tools de banco de dados (`tools=[]`) nem texto/sumário do regulamento em `COORDINATOR_INSTRUCTION`.
  - *Como é acionado e por quê:* É o `root_agent` do `Runner` (`mode="chat"`). Isolar a triagem no coordenador mantém o prompt inicial enxuto e impede que todo o regulamento acompanhe cada turno da conversa.
- **Especialista em Reservas (`reservas_agent` em `src/agents/reservas_agent.py`, `build_reservas_agent`):**
  - *Responsabilidade:* Listar áreas/taxas, consultar disponibilidade cega por data, listar reservas ativas do apartamento da sessão, solicitar/efetivar reservas e cancelar reservas próprias com as 5 tools de `ReservasToolset` (`src/tools/reservas_tools.py`).
  - *Como é acionado e por quê:* Registrado em `sub_agents` de `aurora_coordinator` e acionado via `transfer_to_agent` em `mode="chat"`. O `mode="chat"` preserva `event.author == "reservas_agent"` na sessão persistida, garantindo que o `Runner` devolva a retomada de `adk_request_confirmation` exatamente ao agente que originou a pendência — mesmo após reiniciar a API (ao contrário de `AgentTool`, que cria sessão filha efêmera em `InMemorySessionService`).
- **Especialista em Visitantes (`visitantes_agent` em `src/agents/visitantes_agent.py`, `build_visitantes_agent`):**
  - *Responsabilidade:* Listar visitantes autorizados do apartamento da sessão e iniciar solicitações de autorização de entrada na portaria com as 2 tools de `VisitantesToolset` (`src/tools/visitantes_tools.py`).
  - *Como é acionado e por quê:* Registrado em `sub_agents` e acionado via `transfer_to_agent` em `mode="chat"` pelo mesmo motivo transacional de `reservas_agent`: garantir retomada determinística do fluxo HITL persistido em SQLite após `POST /sessoes/{session_id}/confirmacoes`.
- **Especialista no Regulamento (`regulamento_agent` em `src/agents/regulamento_agent.py`, `build_regulamento_agent`):**
  - *Responsabilidade:* Responder dúvidas normativas com base em `dados/regulamento.md` usando `consultar_regulamento` (`src/tools/regulamento_tools.py`). Recebe em `build_regulamento_instruction` apenas o sumário dos 14 títulos (`RegulationIndexer.format_summary`).
  - *Como é acionado e por quê:* Registrado em `sub_agents` de `aurora_coordinator` com `mode="single_turn"`. No Google ADK `2.14.0`, subagentes `single_turn` são convertidos internamente pelo `LlmAgent` em `_SingleTurnAgentTool` sobre a mesma sessão: assim a chamada de tool aparece em `GET /sessoes/{session_id}/eventos` e o turno retorna automaticamente para `aurora_coordinator` sem precisar de transferência manual de volta.

### Persistência unificada (`src/storage/`)

Tanto `AuroraSqliteSessionService` (em `src/services/assistant_service.py`) quanto o domínio (`reservas`, `reserva_sequencia`, `visitantes` e `confirmacoes`, definidos em `DOMAIN_SCHEMA_SQL` de `src/storage/database.py`) compartilham o mesmo arquivo SQLite (`AURORA_DB_PATH`, padrão `aurora_runtime.db`). O catálogo (`Catalog` em `src/catalog.py`) e o seed (`seed_if_empty` / `restore_initial_state` em `src/storage/seed.py`) leem `dados/` apenas em modo somente-leitura, sem nunca alterar os arquivos originais.

---

## Garantias

As cinco garantias exigidas pelo desafio residem no código Python e no schema SQLite — o modelo conduz o diálogo e escolhe a tool, mas **não consegue burlar nem flexibilizar nenhuma regra**:

### 1. Cobrança ou acesso só com confirmação
- **Arquivos e trechos:** `ReservasToolset.criar_reserva` (`src/tools/reservas_tools.py`), `VisitantesToolset.autorizar_visitante` (`src/tools/visitantes_tools.py`), `ConfirmacoesRepository.ensure_pending` / `ConfirmacoesRepository.resolve_pending` (`src/storage/repositories.py`), `AssistantService.send_message` / `AssistantService.resolve_confirmation` (`src/services/assistant_service.py`), `processar_confirmacao` (`src/api/routes.py`), `ConfirmacaoRequest` (`src/api/schemas.py`) e `ConfirmationConflictError` (`src/api/errors.py`).
- **Como funciona:**
  - Áreas pagas (`area_info.requires_confirmation` quando `taxa > 0`, i.e., `salao-de-festas` e `churrasqueira`) e toda chamada a `autorizar_visitante` verificam `tool_context.tool_confirmation`. Quando `None`, nenhuma gravação ocorre: a tool chama `tool_context.request_confirmation(...)`, emitindo `adk_request_confirmation`, e `AssistantService._sync_pending_confirmations` grava o pedido em `confirmacoes` com `status = 'pendente'`, expondo `{id, acao, detalhes}` em `confirmacoes_pendentes`.
  - Áreas gratuitas (`quadra`, `taxa == 0`) em `ReservasToolset.criar_reserva` e cancelamentos próprios em `ReservasToolset.cancelar_reserva` gravam imediatamente sem pedir confirmação.
  - Mensagens enviadas em `POST /sessoes/{session_id}/mensagens` passam por `AssistantService.send_message` apenas como `types.Part.from_text` e nunca tocam em `ConfirmacoesRepository.resolve_pending`.
  - Somente `POST /sessoes/{session_id}/confirmacoes` (validando booleano estrito `StrictBool` em `ConfirmacaoRequest`) executa `ConfirmacoesRepository.resolve_pending` com `UPDATE confirmacoes ... WHERE id = ? AND session_id = ? AND status = 'pendente'`. Quando `cursor.rowcount != 1` (id inexistente, de outra sessão ou já respondido), levanta `ConfirmationConflictError` → HTTP `409 CONFIRMATION_CONFLICT` sem reexecutar a tool. Só quando `rowcount == 1` o `FunctionResponse(name="adk_request_confirmation", response={"confirmed": bool(aprovado)})` é enviado ao `Runner`.
- **Por que não depende do que o modelo decide:** Mesmo que o usuário escreva *"já estou confirmando aqui"* e a LLM tente acionar a tool novamente, `tool_context.tool_confirmation` é preenchido exclusivamente pelo runtime do ADK após o `FunctionResponse` originado na rota `/confirmacoes`; e o SQL `WHERE status = 'pendente'` impede qualquer dupla execução ou uso de `id` inválido.

### 2. Cada sessão pertence a um apartamento
- **Arquivos e trechos:** `AssistantService.create_session` (`src/services/assistant_service.py`), `Catalog.apartment_exists` / `Catalog.other_apartments` (`src/catalog.py`), `_resolve_session_apartamento` (`src/tools/reservas_tools.py` e `src/tools/visitantes_tools.py`), `ReservasRepository.check_disponibilidade` / `ReservasRepository.list_by_apartamento` / `ReservasRepository.cancel_reserva` / `VisitantesRepository.list_by_apartamento` (`src/storage/repositories.py`) e `build_guardrail_policy` / `sanitize_text` / `sanitize_structure` (`src/security/guardrails.py`).
- **Como funciona:**
  - `POST /sessoes` valida o apartamento em `Catalog.apartment_exists` e grava `state={"apartamento": normalized_apt}` na criação da sessão.
  - Nenhuma tool de reservas ou visitantes declara `apartamento` em sua assinatura exposta ao modelo; todas leem `tool_context.state["apartamento"]` por `_resolve_session_apartamento`.
  - `ReservasRepository.check_disponibilidade` executa apenas `SELECT 1 FROM reservas WHERE area = ? AND data = ? AND status = 'ativa' LIMIT 1`, retornando `{area, data, disponivel}` sem jamais consultar `apartamento` ou `codigo`. `ReservasRepository.list_by_apartamento`, `VisitantesRepository.list_by_apartamento` e `ReservasRepository.cancel_reserva` filtram obrigatoriamente por `WHERE ... apartamento = ?`.
  - Na saída de `/mensagens`, `/confirmacoes` e `/eventos`, `AssistantService` constrói `GuardrailPolicy` via `build_guardrail_policy` e aplica `sanitize_text` / `sanitize_structure` para mascarar qualquer código `RSV-*` de terceiros, nomes de moradores/visitantes de outros apartamentos e números de outras unidades.
- **Por que não depende do que o modelo decide:** O número do apartamento nunca vem de argumento gerado pelo modelo nem do prompt; as queries SQL são escopadas pelo `session.state` imutável e a camada determinística de guardrails filtra respostas e eventos mesmo se o texto citar dados de outra unidade.

### 3. Nada se perde no reinício
- **Arquivos e trechos:** `AuroraSqliteSessionService` e `AssistantService` (`src/services/assistant_service.py`), `open_db` e `init_database` (`src/storage/database.py`), `seed_if_empty` e `restore_initial_state` (`src/storage/seed.py`), `ReservasRepository.create_reserva` e `VisitantesRepository.create_visitante` (`src/storage/repositories.py`), `lifespan` (`src/api/app.py`) e `run_restore` (`src/cli.py`).
- **Como funciona:**
  - `AuroraSqliteSessionService` (subclasse de `SqliteSessionService` com `PRAGMA journal_mode = WAL` e `PRAGMA busy_timeout = 5000`) persiste sessões, estado (`state["apartamento"]`) e eventos em SQLite; todas as reservas, cancelamentos, visitantes e confirmações ficam nas tabelas de `DOMAIN_SCHEMA_SQL` (acessadas via `open_db` com `PRAGMA journal_mode=WAL`, `PRAGMA busy_timeout=5000` e `PRAGMA foreign_keys=ON`).
  - Na criação de reservas, `ReservasRepository.create_reserva` incrementa monotonicamente `reserva_sequencia` (`ultimo_numero` inicializado no máximo numérico de `dados/reservas.json`, i.e. `4821`), gerando `RSV-4822`, `RSV-4823` etc. Cancelamentos alteram apenas `status = 'cancelada'` e nunca decrementam a sequência.
  - Na inicialização da API (`lifespan` → `AssistantService.initialize`), `seed_if_empty` só carrega os dados de `dados/` se o banco ainda não tiver sido populado; reinícios com `Ctrl+C` preservam sessões, eventos, confirmações pendentes e registros gravados. Apenas `uv run aurora-restore` (`restore_initial_state`) redefine o banco ao estado inicial de `dados/`.
- **Por que não depende do que o modelo decide:** Toda persistência de histórico, pendências e sequência `RSV-*` é executada em SQLite antes/fora do contexto em memória do LLM, sem depender do modelo "lembrar" conversas ou gerar códigos.

### 4. O regulamento é consultado, não carregado
- **Arquivos e trechos:** `RegulationIndexer.load` / `RegulationIndexer.format_summary` / `RegulationIndexer.lookup` (`src/regulation/indexer.py`), `consultar_regulamento` / `build_consultar_regulamento_tool` (`src/tools/regulamento_tools.py`), `build_regulamento_instruction` / `build_regulamento_agent` (`src/agents/regulamento_agent.py`) e `COORDINATOR_INSTRUCTION` (`src/agents/root_agent.py`).
- **Como funciona:**
  - `COORDINATOR_INSTRUCTION` em `src/agents/root_agent.py` não contém nenhum artigo nem sumário de `dados/regulamento.md`.
  - `RegulationIndexer.load` indexa os 14 capítulos (`## Capítulo I` a `## Capítulo XIV`) na partida em memória e `build_regulamento_instruction` injeta no `regulamento_agent` apenas o sumário dos 14 títulos (`RegulationIndexer.format_summary`), configurado em `mode="single_turn"`.
  - Quando consultada sobre um tema (como horário da piscina aos domingos), a tool `consultar_regulamento` chama `RegulationIndexer.lookup` e devolve exclusivamente `{capitulo, titulo, conteudo}` daquele único capítulo (ex.: `Capítulo IV: Piscina`, `Art. 22, II`: fechamento às `20h`).
- **Por que não depende do que o modelo decide:** Mesmo que o modelo tente uma busca genérica ou inválida, a função `consultar_regulamento` retorna no máximo 1 `ChapterEntry` (ou apenas a lista compacta de títulos em caso de chave não encontrada), impedindo fisicamente que outros capítulos do arquivo entrem na `FunctionResponse` e nos eventos da sessão.

### 5. Dois moradores, uma reserva
- **Arquivos e trechos:** índice parcial `uq_reservas_area_data_ativa` em `DOMAIN_SCHEMA_SQL` (`src/storage/database.py`), `open_db` (`src/storage/database.py`), `ReservasRepository.create_reserva` (`src/storage/repositories.py`) e tratamento em `ReservasToolset.criar_reserva` (`src/tools/reservas_tools.py`).
- **Como funciona:**
  - `DOMAIN_SCHEMA_SQL` define `CREATE UNIQUE INDEX IF NOT EXISTS uq_reservas_area_data_ativa ON reservas(area, data) WHERE status = 'ativa'`.
  - Ao efetivar uma gravação, `ReservasRepository.create_reserva` abre uma transação `BEGIN IMMEDIATE`, lê o próximo número de `reserva_sequencia` e executa `INSERT INTO reservas`. Em disputa simultânea pela mesma `(area, data)`, o SQLite serializa a escrita: a primeira transação comita e a segunda recebe `sqlite3.IntegrityError`, que faz `await db.rollback()` (não desperdiçando código) e retorna `CreateReservaOutcome(sucesso=False, error_code=AREA_UNAVAILABLE_ON_DATE)`. A tool converte esse retorno em mensagem explicativa normal e a rota responde HTTP `200`.
- **Por que não depende do que o modelo decide:** A exclusividade é imposta pelo próprio motor SQLite no instante do `INSERT` dentro de `BEGIN IMMEDIATE`, e não por uma checagem prévia (`check-then-act`) nem por instrução de prompt.

---

## Como rodar

### 1. Pré-requisitos e instalação

Tenha instalado **Python 3.12+** e **`uv`**. Na raiz do repositório (`mba-ia-desafio-criacao-agente/`):

```bash
uv sync
```

### 2. Variáveis de ambiente (`.env`)

Copie `.env.example` para `.env` e preencha sua chave do Google AI Studio em `GOOGLE_API_KEY`:

```bash
cp .env.example .env
```

Variáveis suportadas por `Settings` (`src/config.py`):
- `GOOGLE_API_KEY`: chave de API do Gemini no Google AI Studio (**obrigatória** para execução com o modelo real).
- `GEMINI_MODEL`: modelo Gemini utilizado pelos agentes (padrão: `gemini-2.5-flash`).
- `AURORA_DB_PATH`: caminho do arquivo SQLite (padrão: `aurora_runtime.db`).
- `AURORA_DATA_DIR`: diretório somente-leitura com os dados iniciais do condomínio (padrão: `dados`).
- `AURORA_HOST`: endereço de escuta HTTP do Uvicorn (padrão: `0.0.0.0`).
- `AURORA_PORT`: porta HTTP da API (padrão: `8000`).

### 3. Restaurar o estado inicial (`aurora-restore`)

Para limpar sessões, eventos e confirmações e restaurar reservas, sequência `RSV-*` e visitantes ao estado inicial de `dados/` (sem alterar nenhum arquivo em `dados/`):

```bash
uv run aurora-restore
```

### 4. Subir a API HTTP (`aurora-api`)

```bash
uv run aurora-api
```

A API responderá em `http://localhost:8000` com as 6 rotas do contrato:
- `POST /sessoes`
- `POST /sessoes/{session_id}/mensagens`
- `POST /sessoes/{session_id}/confirmacoes`
- `GET /sessoes/{session_id}/eventos` (retorna lista JSON)
- `GET /apartamentos/{numero}/reservas` (retorna lista JSON de reservas ativas)
- `GET /apartamentos/{numero}/visitantes` (retorna lista JSON de visitantes autorizados)

### 5. Testes automatizados e lint

```bash
uv run pytest
uv run ruff check src tests
```
