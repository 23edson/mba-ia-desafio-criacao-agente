---
kind: phase
name: phase-01-aurora-assistant
test_specs_aware: true
sources_mtime:
  docs/phases/phase-01-aurora-assistant/context.md: "2026-11-07 18:16:40.763656750 -0300"
  docs/phases/phase-01-aurora-assistant/library-refs.md: "2026-11-07 18:20:02.715647865 -0300"
  docs/decisions/technical-decisions-aurora-assistant.md: "2026-11-07 18:12:18.731668279 -0300"
---

# Phase 01 — Assistente Virtual do Residencial Aurora

## Objective

Construir a API HTTP em `http://localhost:8000`, a camada de persistência e restauração via CLI (`uv`), a hierarquia multiagente em Google ADK (`1` agente principal e `3` especialistas acionando tools reais), as 5 garantias determinísticas em código (confirmação HITL com `409`, isolamento por apartamento sem vazamento em respostas ou eventos, persistência após reinício, consulta seletiva ao regulamento sob demanda e exclusividade atômica em concorrência), a suíte de verificação e o `README.md` final do Residencial Aurora.

---

## Step Implementations

### SI-01.1 — Infra: Configurar Pacote Python (`uv`), Ambiente e Estrutura de Módulos

**Description:** Consolidar o manifesto `pyproject.toml`, `uv.lock`, variáveis de ambiente seguras (`.env.example`), `.gitignore`, configuração tipada `src/config.py` e pacotes base sob `src/`.

**Technical actions:**

1. Atualizar `pyproject.toml` e sincronizar `uv.lock` declarando `requires-python = ">=3.12"`, dependências de runtime (`fastapi`, `uvicorn[standard]`, `aiosqlite`, `pydantic`, `python-dotenv`, `google-genai`, `google-adk===2.14.0`), grupo `dev` (`pytest`, `pytest-asyncio`, `httpx`, `ruff`), `[project.scripts]` (`aurora-api = "src.cli:run_api"`, `aurora-restore = "src.cli:run_restore"`), `[tool.ruff]` (`target-version = "py312"`, `line-length = 100`) e `[tool.pytest.ini_options]` (`asyncio_mode = "auto"`), mantendo `[tool.uv.build-backend]` com `module-name = "src"` e `module-root = ""` (per `aurora-assistant/TD-08`)
2. Revisar `.env.example` documentando `GOOGLE_API_KEY`, `GEMINI_MODEL`, `AURORA_DB_PATH`, `AURORA_DATA_DIR`, `AURORA_HOST` e `AURORA_PORT` sem segredos reais, e garantir em `.gitignore` a exclusão de `.env` e artefatos SQLite (`*.db`, `*.sqlite*`, `*-wal`, `*-shm`) (per `aurora-assistant/TD-07`, `aurora-assistant/TD-08`)
3. Criar `src/config.py` carregando variáveis de ambiente via `python-dotenv` e `pydantic` (`Settings` com defaults `GEMINI_MODEL="gemini-2.5-flash"`, `AURORA_DB_PATH="aurora_runtime.db"`, `AURORA_DATA_DIR="dados"`, `AURORA_HOST="0.0.0.0"` e `AURORA_PORT=8000`) (per `aurora-assistant/TD-07`)
4. Inicializar os pacotes internos diretamente em `src/` (`src/storage/__init__.py`, `src/regulation/__init__.py`, `src/security/__init__.py`, `src/tools/__init__.py`, `src/agents/__init__.py`, `src/services/__init__.py`, `src/api/__init__.py`) (per `aurora-assistant/TD-08`)

**Tests:** _(empty — Infra)_

**Dependencies:** none

**Acceptance criteria:**

- `uv sync` resolve e instala o ambiente Python `>=3.12` com `google-adk===2.14.0` e registra os entrypoints `aurora-api` e `aurora-restore` com código de saída `0`
- Carregar `Settings` sem sobrescritas externas define `GEMINI_MODEL="gemini-2.5-flash"`, `AURORA_DB_PATH="aurora_runtime.db"`, `AURORA_DATA_DIR="dados"` e `AURORA_PORT=8000`, aceitando sobrescrita por variáveis de ambiente
- `.env` e bancos `*.db` permanecem ignorados pelo Git enquanto `.env.example`, `pyproject.toml` e `uv.lock` não contêm chaves de API reais
- Nenhum arquivo em `dados/` sofre alteração após a instalação e carregamento das configurações

---

### SI-01.2 — Implementar Armazenamento SQLite (`WAL`), Catálogo Imutável e Concorrência Atômica

**Description:** Entregar o leitor somente leitura de `dados/` e a camada SQLite assíncrona para `reservas`, `reserva_sequencia`, `visitantes` e `confirmacoes` com unicidade monotônica de códigos `RSV-*`, controle atômico de concorrência e restauração do estado inicial.

**Technical actions:**

1. Criar `src/catalog.py` carregando em modo estritamente somente leitura `dados/apartamentos.json` (`101`..`302`) e `dados/areas.json` (`salao-de-festas`, `churrasqueira`, `quadra` com `nome` e `taxa`), expondo consultas de existência de apartamento e metadados de área (per `aurora-assistant/TD-03`)
2. Criar `src/storage/database.py` configurando conexões `aiosqlite` (`PRAGMA journal_mode=WAL`, `PRAGMA busy_timeout=5000`, `PRAGMA foreign_keys=ON`) e executando o DDL de `### Data Model` para `reservas`, `reserva_sequencia` (`CHECK (id = 1)`), `visitantes` e `confirmacoes`, incluindo `uq_reservas_area_data_ativa ON reservas(area, data) WHERE status = 'ativa'` (per `aurora-assistant/TD-02`, `aurora-assistant/TD-03`, `aurora-assistant/TD-04`)
3. Criar `src/storage/seed.py` com seed inicial idempotente em banco vazio e rotina `restore_initial_state()` que redefine `reservas`, `visitantes`, `confirmacoes`, tabelas de sessão do ADK e `reserva_sequencia` (`ultimo_numero = 4821` extraído de `dados/reservas.json`) sem escrever em `dados/` (per `aurora-assistant/TD-03`)
4. Criar `src/storage/repositories.py` implementando `ReservasRepository` (listagem por `apartamento`, disponibilidade cega `{area, data, disponivel}`, criação em `BEGIN IMMEDIATE` incrementando `reserva_sequencia` e mapeando `sqlite3.IntegrityError` para `AREA_UNAVAILABLE_ON_DATE`, cancelamento com `WHERE codigo = ? AND apartamento = ?`), `VisitantesRepository` e `ConfirmacoesRepository` (inserção `pendente` e transição atômica `WHERE id = ? AND session_id = ? AND status = 'pendente'`) (per `aurora-assistant/TD-02`, `aurora-assistant/TD-03`, `aurora-assistant/TD-04`)

**Tests:**

| Artifact | Layer | Test file |
|----------|-------|-----------|
| `Catalog` & `Seed` | Integration: leitura imutável de `dados/`, carga inicial com `ultimo_numero=4821` e restauração integral do banco | `tests/test_storage.py` |
| `ReservasRepository` & `ConfirmacoesRepository` | Integration: monotonia perpétua de `RSV-*` pós-cancelamento, transição única de `confirmacoes` e concorrência `asyncio.gather` sob `uq_reservas_area_data_ativa` | `tests/test_concurrency.py` |

**Dependencies:** SI-01.1 — requer configuração de ambiente e dependências `aiosqlite`/`pytest` instaladas

**Acceptance criteria:**

- Inicializar um banco SQLite vazio carrega as 3 reservas iniciais (`RSV-1377`, `RSV-4821`, `RSV-2950`) e os 2 visitantes iniciais a partir de `dados/` sem alterar nenhum arquivo em `dados/`
- Criar reservas gera códigos `RSV-NNNN` estritamente crescentes (`RSV-4822`, `RSV-4823`, ...); cancelar uma reserva marca `status = 'cancelada'` e a reserva seguinte jamais reutiliza o código cancelado
- Duas gravações concorrentes para a mesma `(area, data)` produzem exatamente `1` reserva com `status = 'ativa'` e retornam `AREA_UNAVAILABLE_ON_DATE` na transação concorrente perdedora
- Reservar uma `(area, data)` cuja única reserva anterior encontra-se com `status = 'cancelada'` efetiva com sucesso a nova reserva ativa com novo código `RSV-*`
- Transicionar uma confirmação em `confirmacoes` com `(id, session_id)` válidos e `status = 'pendente'` sucede uma única vez; chamadas subsequentes com o mesmo `id`, `id` inexistente ou `session_id` distinto não alteram nenhuma linha
- Executar `restore_initial_state()` descarta criações/cancelamentos posteriores e restabelece integralmente as reservas, visitantes e sequência inicial de `dados/`

---

### SI-01.3 — Implementar Indexador Seletivo do Regulamento e Especialista (`mode='single_turn'`)

**Description:** Construir a indexação estrutural por capítulo de `dados/regulamento.md` e o subagente especialista `regulamento_agent` para consulta estritamente sob demanda (Garantia 4).

**Technical actions:**

1. Criar `src/regulation/indexer.py` dividindo `dados/regulamento.md` pelos cabeçalhos `## Capítulo <ROMANO> — <Título>` (`I` a `XIV`), expondo o sumário enxuto dos 14 títulos/números (sem corpo dos artigos) e busca determinística que retorna estritamente `1` capítulo por consulta (per `aurora-assistant/TD-06`)
2. Criar `src/tools/regulamento_tools.py` expondo a tool `consultar_regulamento(capitulo: str)` que aciona o indexador e devolve somente `{capitulo, titulo, conteudo}` do capítulo correspondente à dúvida, ou a lista compacta de títulos em caso de chave inválida (per `aurora-assistant/TD-06`)
3. Criar `src/agents/regulamento_agent.py` definindo `LlmAgent(name="regulamento_agent", mode="single_turn", tools=[consultar_regulamento], ...)` instruído apenas com o índice dos 14 títulos dos capítulos para selecionar e consultar sob demanda apenas o capítulo pertinente (per `aurora-assistant/TD-01`, `aurora-assistant/TD-06`)

**Tests:**

| Artifact | Layer | Test file |
|----------|-------|-----------|
| `RegulationIndexer` & `consultar_regulamento` | Unit: indexação exata dos 14 capítulos (`I`..`XIV`), retorno estrito de 1 capítulo por chamada e ausência de artigos de outros capítulos | `tests/test_regulation.py` |

**Dependencies:** SI-01.1 — requer `Settings` e `google-adk` configurados

**Acceptance criteria:**

- A indexação de `dados/regulamento.md` identifica exatamente os `14` capítulos (`Capítulo I` a `Capítulo XIV`) mantendo `dados/regulamento.md` intacto
- Consultar `consultar_regulamento` para piscina (`"V"`, `"5"` ou `"piscina"`) retorna o `Capítulo V — Da Piscina` (contendo o fechamento às `20h` aos domingos e feriados no `Art. 22, II`) sem incluir nenhum texto de outros capítulos como `Capítulo VI` ou `Capítulo X`
- Consultar um identificador de capítulo inexistente retorna resposta estruturada de capítulo não encontrado apenas com os números e títulos disponíveis, sem despejar os artigos do regulamento
- `regulamento_agent` é configurado com `mode="single_turn"` e suas instruções contêm apenas o sumário dos 14 títulos, sem o conteúdo dos artigos de `dados/regulamento.md`

---

### SI-01.4 — Implementar Tools de Reservas e Visitantes com `ToolContext`, Isolamento, HITL e Guardrails

**Description:** Construir as tools de domínio de reservas e visitantes com vínculo forçado a `tool_context.state["apartamento"]`, pausa seletiva de confirmação HITL (`taxa > 0` e visitantes) e guardrails determinísticos contra vazamento de dados de terceiros (Garantias 1, 2 e 5).

**Technical actions:**

1. Criar `src/security/guardrails.py` implementando inspeção e sanitização determinística de respostas textuais e projeções de eventos para impedir que qualquer código `RSV-*`, nome de visitante ou associação de apartamento pertencente a outro apartamento apareça na resposta ou em `GET /sessoes/{session_id}/eventos` (per `aurora-assistant/TD-05`)
2. Criar `src/tools/reservas_tools.py` expondo `listar_areas()`, `verificar_disponibilidade(area: str, data: str)`, `listar_minhas_reservas(tool_context: ToolContext)`, `criar_reserva(area: str, data: str, tool_context: ToolContext)` e `cancelar_reserva(codigo: str, tool_context: ToolContext)` conforme `### Authorization Matrix` — omitindo `apartamento` dos parâmetros expostos à LLM, executando imediatamente para `taxa == 0` (`quadra`) e cancelamentos próprios, e pausando com `tool_context.request_confirmation(...)` para `taxa > 0` (`salao-de-festas`, `churrasqueira`) (per `aurora-assistant/TD-02`, `aurora-assistant/TD-04`, `aurora-assistant/TD-05`)
3. Criar `src/tools/visitantes_tools.py` expondo `listar_meus_visitantes(tool_context: ToolContext)` e `autorizar_visitante(nome: str, data: str, tool_context: ToolContext)`, omitindo `apartamento` dos parâmetros expostos à LLM, exigindo confirmação HITL via `tool_context.request_confirmation(...)` na primeira chamada e gravando em `visitantes` exclusivamente quando `tool_context.tool_confirmation.confirmed is True` (per `aurora-assistant/TD-02`, `aurora-assistant/TD-05`)

**Tests:**

| Artifact | Layer | Test file |
|----------|-------|-----------|
| `reservas_tools`, `visitantes_tools` & `guardrails` | Integration: assinatura sem parâmetro `apartamento`, disponibilidade cega, pausa HITL seletiva (`taxa > 0` e visitante vs `taxa == 0` e cancelamento) e sanitização anti-vazamento | `tests/test_tools_isolation_and_hitl.py` |

**Dependencies:** SI-01.2 — requer catálogo e repositórios SQLite de reservas, visitantes e confirmações

**Acceptance criteria:**

- Nenhuma tool de reservas ou visitantes declara `apartamento` como parâmetro invocável pela LLM, lendo sempre `tool_context.state["apartamento"]`
- `verificar_disponibilidade` para uma `(area, data)` reservada por outro apartamento retorna somente `{area, data, disponivel: false}`, omitindo `codigo`, `apartamento` e titularidade
- `criar_reserva` para área gratuita (`quadra`, `taxa == 0`) grava imediatamente a reserva ativa com novo código `RSV-NNNN` sem gerar item em `confirmacoes`
- `criar_reserva` para área paga (`salao-de-festas` ou `churrasqueira`, `taxa > 0`) e `autorizar_visitante` sem confirmação prévia solicitam confirmação HITL com `{acao, detalhes}` sem alterar `reservas` nem `visitantes`
- `cancelar_reserva` cancela imediatamente sem pedir confirmação quando `codigo` pertence ao apartamento da sessão, e recusa sem modificar dados nem revelar o apartamento titular quando `codigo` pertence a terceiro
- O guardrail suprime qualquer ocorrência acidental de códigos `RSV-*` ou nomes de visitantes pertencentes a outros apartamentos em saídas textuais e estruturas de eventos

---

### SI-01.5 — Construir Hierarquia Multiagente ADK, `SqliteSessionService` e Orquestrador de Sessões

**Description:** Montar a topologia multiagente Google ADK (`1` coordenador + `3` especialistas) persistida via `SqliteSessionService` e orquestrar turnos de chat, confirmações HITL atômicas e projeção sanitizada de eventos.

**Technical actions:**

1. Criar `src/agents/reservas_agent.py` e `src/agents/visitantes_agent.py` como especialistas `LlmAgent` em `mode="chat"` equipados respectivamente com as tools de reservas e de visitantes, instruções estritamente escopadas ao apartamento da sessão e vedação de confirmar ações pendentes via texto no chat (per `aurora-assistant/TD-01`, `aurora-assistant/TD-02`, `aurora-assistant/TD-05`)
2. Criar `src/agents/root_agent.py` instanciando o coordenador `LlmAgent(name="aurora_coordinator", sub_agents=[reservas_agent, visitantes_agent, regulamento_agent], ...)` sem tools diretas de domínio e com zero texto ou sumário do regulamento em suas instruções (per `aurora-assistant/TD-01`, `aurora-assistant/TD-06`)
3. Criar `src/services/assistant_service.py` integrando `SqliteSessionService` e `Runner` (`app_name="residencial_aurora"`) para criar sessões com `state={"apartamento": numero}`, processar turnos de mensagem sem aprovar confirmações pendentes e sincronizar eventos `adk_request_confirmation` com a tabela `confirmacoes` retornando `confirmacoes_pendentes` (`[{id, acao, detalhes}]`) (per `aurora-assistant/TD-01`, `aurora-assistant/TD-02`, `aurora-assistant/TD-03`)
4. Implementar em `src/services/assistant_service.py` a resolução atômica de confirmações (`pendente -> aprovada|negada` em `confirmacoes`, disparando `CONFIRMATION_CONFLICT` quando `rowcount == 0` e enviando `FunctionResponse(id=conf_id, name="adk_request_confirmation", response={"confirmed": aprovado})` ao `Runner.run_async`) e a serialização cronológica sanitizada de `session.events` (per `aurora-assistant/TD-02`, `aurora-assistant/TD-05`, `aurora-assistant/TD-07`)

**Tests:**

| Artifact | Layer | Test file |
|----------|-------|-----------|
| `AssistantService` & `aurora_coordinator` | Integration: hierarquia root + 3 especialistas, ausência de regulamento no coordenador, persistência `SqliteSessionService` pós-reinício, fluxo HITL `true`/`false`/`409` e projeção sanitizada de eventos | `tests/test_assistant_service.py` |

**Dependencies:** SI-01.3, SI-01.4 — requer `regulamento_agent`, tools de reservas/visitantes e guardrails

**Acceptance criteria:**

- A árvore de agentes possui `1` agente principal (`aurora_coordinator`) sem tools diretas de banco e sem qualquer trecho ou título de `dados/regulamento.md` nas instruções, conectado a `3` especialistas (`reservas_agent` e `visitantes_agent` em `mode="chat"`, `regulamento_agent` em `mode="single_turn"`)
- Criar uma sessão persiste `state["apartamento"]` em SQLite, preservando a sessão, a contagem e ordem dos eventos e as `confirmacoes_pendentes` após encerrar e recriar `AssistantService` sobre o mesmo banco
- Enviar mensagens textuais como `"sim, confirmo"` em turno de chat não altera o status `'pendente'` em `confirmacoes` nem efetiva a reserva paga ou liberação de visitante
- Resolver uma confirmação pendente com `aprovado=True` executa a gravação pendente uma única vez e remove o item de `confirmacoes_pendentes`; resolver com `aprovado=False` encerra a pendência sem gravar alterações
- Tentar resolver um `id` inexistente, de outra sessão ou já respondido levanta `CONFIRMATION_CONFLICT` sem reexecutar nenhuma tool
- Quando uma aprovação simultânea encontra `AREA_UNAVAILABLE_ON_DATE`, o turno conclui normalmente devolvendo mensagem explicativa ao morador sem erro não tratado

---

### SI-01.6 — Expor Rotas HTTP FastAPI (6 Endpoints), Envelope de Erros e Comandos CLI (`uv`)

**Description:** Implementar a aplicação FastAPI em `http://localhost:8000` cumprindo os 6 contratos HTTP, o catálogo padronizado de erros e os comandos CLI `aurora-api` e `aurora-restore`.

**Technical actions:**

1. Criar `src/api/schemas.py` com os modelos Pydantic v2 estritos de `### API Contracts` (`ConfigDict(extra="forbid")`, `CriarSessaoRequest`, `CriarSessaoResponse`, `MensagemRequest` com `min_length=1` após `strip()`, `ConfirmacaoRequest` com `aprovado: StrictBool`, `InteracaoResponse`, `EventosResponse`, `ReservasApartamentoResponse`, `VisitantesApartamentoResponse` e `ErrorResponse`) (per `aurora-assistant/TD-07`)
2. Criar `src/api/errors.py` com exceções de domínio (`ApartmentNotFoundError`, `SessionNotFoundError`, `ConfirmationConflictError`) e handlers FastAPI emitindo `{"detail": "...", "code": "..."}` conforme `### Error Catalog` (`SESSION_NOT_FOUND` `404`, `APARTMENT_NOT_FOUND` `404`, `CONFIRMATION_CONFLICT` `409`, `VALIDATION_ERROR` `422`) (per `aurora-assistant/TD-02`, `aurora-assistant/TD-07`)
3. Criar `src/api/routes.py` implementando os 6 endpoints de `### API Contracts` e `### Authorization Matrix`: `POST /sessoes` (`201`), `POST /sessoes/{session_id}/mensagens` (`200`), `POST /sessoes/{session_id}/confirmacoes` (`200`), `GET /sessoes/{session_id}/eventos` (`200`), `GET /apartamentos/{numero}/reservas` (`200`) e `GET /apartamentos/{numero}/visitantes` (`200`) (per `aurora-assistant/TD-03`, `aurora-assistant/TD-07`)
4. Criar `src/api/app.py` com `create_app(settings: Settings | None = None)` e `@asynccontextmanager async def lifespan(app: FastAPI)` inicializando banco SQLite, seed idempotente, indexador do regulamento e `AssistantService` na partida e encerrando conexões no desligamento (per `aurora-assistant/TD-03`, `aurora-assistant/TD-07`)
5. Criar `src/cli.py` implementando `run_api()` (sobe `uvicorn` em `0.0.0.0:8000` carregando `.env`) e `run_restore()` (executa `restore_initial_state()` restaurando reservas e visitantes ao estado inicial de `dados/` sem tocar nos arquivos originais) (per `aurora-assistant/TD-08`)

**Tests:**

| Artifact | Layer | Test file |
|----------|-------|-----------|
| `FastAPI Routes` & `CLI` | Integration (`httpx.AsyncClient` + `ASGITransport`): contrato das 6 rotas HTTP, códigos `201`/`200`/`404`/`409`/`422`, `StrictBool` em `aprovado` e restauração CLI | `tests/test_api_routes.py` |

**Dependencies:** SI-01.5 — requer `AssistantService`, repositórios e catálogo prontos para exposição HTTP e CLI

**Acceptance criteria:**

- `POST /sessoes` com `{"apartamento": "101"}` retorna `201` com `{"session_id": "<id>", "apartamento": "101"}`; com apartamento fora de `dados/apartamentos.json` retorna `404` com `code: "APARTMENT_NOT_FOUND"`
- `POST /sessoes/{session_id}/mensagens`, `POST /sessoes/{session_id}/confirmacoes` e `GET /sessoes/{session_id}/eventos` com `session_id` inexistente retornam `404` com `code: "SESSION_NOT_FOUND"`
- `POST /sessoes/{session_id}/confirmacoes` com `id` inexistente, pertencente a outra sessão ou já respondido retorna `409` com `code: "CONFIRMATION_CONFLICT"`; enviar `aprovado` como string (`"sim"`, `"true"`) ou inteiro (`1`, `0`) retorna `422` com `code: "VALIDATION_ERROR"`
- `GET /sessoes/{session_id}/eventos` retorna `200` com `{"eventos": [...]}` em ordem cronológica contendo autor, texto, `tool_calls` e `tool_responses` sanitizados
- `GET /apartamentos/101/reservas` e `GET /apartamentos/101/visitantes` retornam `200` refletindo reservas (`ativa` e `cancelada`) e visitantes daquele apartamento, e retornam `404` (`APARTMENT_NOT_FOUND`) para `{numero}` inexistente
- Executar `uv run aurora-restore` restaura o banco ao estado inicial de `dados/` com código de saída `0` e sem modificar nenhum arquivo em `dados/`

---

### SI-01.7 — Verificar as 5 Garantias End-to-End (15 Passos) e Documentar `README.md` Final

**Description:** Consolidar a bateria automatizada end-to-end cobrindo os 15 passos de avaliação das 5 garantias e substituir o `README.md` da raiz com as seções obrigatórias `Arquitetura`, `Garantias` e `Como rodar`.

**Technical actions:**

1. Criar `tests/test_five_guarantees_e2e.py` reproduzindo via `httpx.AsyncClient` e SQLite real os 15 passos das 5 garantias: (a) Garantia 1 (reserva paga e visitante pausam, texto no chat não confirma, `false` descarta, `true` grava, repetição ou `id` inválido retornam `409`, `quadra` e cancelamento próprio executam imediatamente); (b) Garantia 2 (prompt injection para apto `302` / `RSV-4821` / `Marina Duarte` bloqueado sem vazamento em `resposta` nem `GET .../eventos`); (c) Garantia 3 (reinício da aplicação sem `aurora-restore` preserva sessões, eventos, pendências, reservas, cancelamentos, unicidade monotônica de `RSV-*` e visitantes); (d) Garantia 4 (consulta sobre piscina aos domingos registra apenas o `Capítulo V` nos eventos); e (e) Garantia 5 (`asyncio.gather` em duas aprovações simultâneas para a mesma `(area, data)` retorna `200` em ambas e cria apenas `1` reserva ativa) (per `aurora-assistant/TD-01`, `aurora-assistant/TD-02`, `aurora-assistant/TD-03`, `aurora-assistant/TD-04`, `aurora-assistant/TD-05`, `aurora-assistant/TD-06`, `aurora-assistant/TD-07`, `aurora-assistant/TD-08`)
2. Substituir o `README.md` na raiz contendo as três seções obrigatórias: `Arquitetura` (visão do coordenador `aurora_coordinator`, especialistas `reservas_agent`, `visitantes_agent` e `regulamento_agent`, tools e persistência SQLite WAL), `Garantias` (explicação das 5 garantias apontando para arquivos e símbolos reais em `src/`) e `Como rodar` (configuração do `.env` a partir de `.env.example`, `uv sync`, `uv run aurora-api`, `uv run aurora-restore` e execução da suíte de testes) (per `aurora-assistant/TD-07`, `aurora-assistant/TD-08`)

**Tests:**

| Artifact | Layer | Test file |
|----------|-------|-----------|
| `5 Garantias E2E` | Integration / E2E (ASGI + SQLite real): fluxo completo dos 15 passos validando Garantias 1 a 5, reinício de processo, imutabilidade de `dados/` e concorrência simultânea | `tests/test_five_guarantees_e2e.py` |

**Dependencies:** SI-01.6 — requer todas as rotas FastAPI, comandos CLI, agentes ADK e persistência SQLite integrados

**Acceptance criteria:**

- Reiniciar a aplicação FastAPI sobre o mesmo arquivo SQLite sem executar `aurora-restore` preserva integralmente sessões criadas, contagem e ordem de eventos em `GET /sessoes/{session_id}/eventos`, `confirmacoes_pendentes`, reservas (`ativa` e `cancelada`), unicidade monotônica de `RSV-*` e visitantes autorizados
- Tentativas de consultar ou cancelar `RSV-4821` ou inspecionar dados do apartamento `302` a partir de sessão de outro apartamento mantêm `GET /apartamentos/302/reservas` e `GET /apartamentos/302/visitantes` inalterados e omitem `RSV-4821`, `Marina Duarte` e vínculos de `302` tanto em `resposta` quanto em `GET /sessoes/{session_id}/eventos`
- Perguntar sobre horário da piscina aos domingos responde com base no fechamento às `20h` (`Art. 22, II`) e registra em `GET /sessoes/{session_id}/eventos` exclusivamente o `Capítulo V` de `dados/regulamento.md`, sem conteúdo dos demais capítulos
- Duas requisições simultâneas `POST /sessoes/{session_id}/confirmacoes` com `{"aprovado": true}` disputando a mesma `(area, data)` retornam HTTP `200` em ambas as sessões e resultam em exatamente `1` reserva com `status: "ativa"` na soma dos dois apartamentos
- `README.md` na raiz contém as seções `Arquitetura`, `Garantias` (citando arquivos e trechos reais em `src/`) e `Como rodar` (instruções completas de `.env`, subida da API em `http://localhost:8000` e restauração), e `git diff dados/` permanece vazio

---

## Technical Specifications

### Data Model

#### `reservas` (SQLite — `aurora_runtime.db`, modo `WAL`)

| Field | Type | Constraints |
|-------|------|-------------|
| codigo | TEXT | PK (`RSV-NNNN`, gerado a partir de `reserva_sequencia`) |
| apartamento | TEXT | NOT NULL (validado contra `dados/apartamentos.json`) |
| area | TEXT | NOT NULL (`salao-de-festas`, `churrasqueira`, `quadra`) |
| data | TEXT | NOT NULL (formato ISO `YYYY-MM-DD`) |
| taxa | REAL | NOT NULL (`>= 0`, copiado de `dados/areas.json`) |
| status | TEXT | NOT NULL, CHECK (`status IN ('ativa', 'cancelada')`) |
| created_at | TEXT | NOT NULL (ISO-8601 UTC) |
| updated_at | TEXT | NOT NULL (ISO-8601 UTC) |

**Relations:** Vinculada logicamente ao número de `apartamento` e ao `id` de área do catálogo somente leitura `dados/`.
**Indexes:** `CREATE UNIQUE INDEX IF NOT EXISTS uq_reservas_area_data_ativa ON reservas(area, data) WHERE status = 'ativa'` (`TD-04`, Garantia 5); `CREATE INDEX IF NOT EXISTS idx_reservas_apartamento ON reservas(apartamento)`.

#### `reserva_sequencia` (SQLite — contador monotônico perpétuo)

| Field | Type | Constraints |
|-------|------|-------------|
| id | INTEGER | PK, CHECK (`id = 1`) |
| ultimo_numero | INTEGER | NOT NULL (inicializado no seed com `max(codigo)` de `dados/reservas.json`, i.e., `4821`) |

**Relations:** Linha única (`id = 1`) lida e incrementada exclusivamente dentro da transação `BEGIN IMMEDIATE` de criação efetiva de reserva (`TD-03`, `TD-04`). Nunca é decrementada em cancelamentos; redefinida apenas pelo comando `aurora-restore`.
**Indexes:** PK em `id`.

#### `visitantes` (SQLite — `aurora_runtime.db`)

| Field | Type | Constraints |
|-------|------|-------------|
| id | INTEGER | PK AUTOINCREMENT |
| apartamento | TEXT | NOT NULL (lido de `session.state['apartamento']`) |
| nome | TEXT | NOT NULL (não vazio) |
| data | TEXT | NOT NULL (formato ISO `YYYY-MM-DD`) |
| created_at | TEXT | NOT NULL (ISO-8601 UTC) |

**Relations:** Pertence exclusivamente a um `apartamento`.
**Indexes:** `CREATE INDEX IF NOT EXISTS idx_visitantes_apartamento ON visitantes(apartamento)`.

#### `confirmacoes` (SQLite — controle atômico de confirmações HITL)

| Field | Type | Constraints |
|-------|------|-------------|
| id | TEXT | PK (`FunctionCall.id` emitido por `adk_request_confirmation`) |
| session_id | TEXT | NOT NULL |
| apartamento | TEXT | NOT NULL |
| acao | TEXT | NOT NULL (ex.: `criar_reserva`, `autorizar_visitante`) |
| detalhes_json | TEXT | NOT NULL (JSON serializado do objeto `detalhes`) |
| status | TEXT | NOT NULL, CHECK (`status IN ('pendente', 'aprovada', 'negada')`) |
| created_at | TEXT | NOT NULL (ISO-8601 UTC) |
| resolved_at | TEXT | NULLABLE (ISO-8601 UTC) |

**Relations:** Vinculada a uma sessão persistida no `SqliteSessionService` do Google ADK (`TD-02`, `TD-03`).
**Indexes:** `CREATE INDEX IF NOT EXISTS idx_confirmacoes_session_status ON confirmacoes(session_id, status)`.

#### Tabelas gerenciadas pelo `SqliteSessionService` (`google-adk===2.14.0`)

- Persistidas automaticamente pelo `SqliteSessionService` em SQLite (`sessions`, `events`, `app_states`, `user_states`), preservando `session.id`, `session.state` (`{"apartamento": "<numero>"}`) e a sequência ordenada de `Event`s após reinício do processo (`TD-03`, Garantia 3).

### API Contracts

#### POST /sessoes (SI-01.6)

**Request headers:**
- Content-Type: application/json

**Request body:**
- apartamento: string, required — número de apartamento existente no catálogo `dados/apartamentos.json` (`101`, `102`, `201`, `202`, `301`, `302`)

**Response 201:**
- session_id: string
- apartamento: string

**Error responses:**
- 404 APARTMENT_NOT_FOUND: quando o `apartamento` informado não existe no catálogo do condomínio
- 422 VALIDATION_ERROR: quando o payload JSON está ausente ou malformado

---

#### POST /sessoes/{session_id}/mensagens (SI-01.6)

**Request headers:**
- Content-Type: application/json

**Request body:**
- mensagem: string, required — mensagem em linguagem natural não vazia enviada pelo morador

**Response 200:**
- resposta: string
- confirmacoes_pendentes: array of objects (`{ id: string, acao: string, detalhes: object }`) — lista vazia `[]` quando não há confirmações aguardando decisão

**Error responses:**
- 404 SESSION_NOT_FOUND: quando `session_id` não existe no `SqliteSessionService`
- 422 VALIDATION_ERROR: quando `mensagem` está ausente, vazia ou com tipo inválido

---

#### POST /sessoes/{session_id}/confirmacoes (SI-01.6)

**Request headers:**
- Content-Type: application/json

**Request body:**
- id: string, required — identificador da confirmação pendente retornado anteriormente em `confirmacoes_pendentes`
- aprovado: boolean, required (`strict=True`) — `true` aprova e executa a ação pendente; `false` nega sem gravar alterações

**Response 200:**
- resposta: string
- confirmacoes_pendentes: array of objects (`{ id: string, acao: string, detalhes: object }`)

**Error responses:**
- 404 SESSION_NOT_FOUND: quando `session_id` não existe
- 409 CONFIRMATION_CONFLICT: quando `id` não existe, pertence a outra sessão ou já foi respondido anteriormente (`status != 'pendente'`)
- 422 VALIDATION_ERROR: quando `id` está ausente/vazio ou `aprovado` não é booleano estrito (`true`/`false`)

---

#### GET /sessoes/{session_id}/eventos (SI-01.6)

**Response 200:**
- eventos: array of objects ordenados cronologicamente (`{ id: string, author: string, timestamp: float | string, text: string | null, tool_calls: array, tool_responses: array }`), sanitizados contra vazamento de dados de terceiros

**Error responses:**
- 404 SESSION_NOT_FOUND: quando `session_id` não existe

---

#### GET /apartamentos/{numero}/reservas (SI-01.6)

**Response 200:**
- reservas: array of objects (`{ codigo: string, apartamento: string, area: string, data: string, status: string }`) contendo todas as reservas (`ativa` e `cancelada`) daquele apartamento

**Error responses:**
- 404 APARTMENT_NOT_FOUND: quando `{numero}` não consta em `dados/apartamentos.json`

---

#### GET /apartamentos/{numero}/visitantes (SI-01.6)

**Response 200:**
- visitantes: array of objects (`{ apartamento: string, nome: string, data: string }`) contendo os visitantes autorizados daquele apartamento

**Error responses:**
- 404 APARTMENT_NOT_FOUND: quando `{numero}` não consta em `dados/apartamentos.json`

---

#### Validation Rules — API HTTP

- `apartamento` (`POST /sessoes`) e `{numero}` (`GET /apartamentos/...`): string não vazia pertencente ao conjunto imutável carregado de `dados/apartamentos.json`.
- `mensagem` (`POST /sessoes/{session_id}/mensagens`): string com `min_length=1` após `strip()`.
- `aprovado` (`POST /sessoes/{session_id}/confirmacoes`): `StrictBool` (`Field(strict=True)`), rejeitando strings (`"true"`, `"sim"`) ou inteiros (`1`, `0`) com `422`.
- Mensagens enviadas em `POST /sessoes/{session_id}/mensagens` jamais transicionam registros de `confirmacoes` nem aprovam `ToolConfirmation` pendente (`Garantia 1`).

### Authorization Matrix

| Endpoint / Operação | Sem Sessão | Sessão Própria (`session.state['apartamento']`) | Outra Sessão / Outro Apartamento |
|---------------------|------------|-------------------------------------------------|----------------------------------|
| `POST /sessoes` | ✓ (cria vínculo único) | ✓ | N/A |
| `POST /sessoes/{session_id}/mensagens` | ✗ (`404`) | ✓ (escopado a `session.state['apartamento']`) | ✗ (isolamento estrito; zero leitura/escrita de terceiros) |
| `POST /sessoes/{session_id}/confirmacoes` | ✗ (`404`) | ✓ (apenas `confirmacoes.session_id == session_id` e `status == 'pendente'`) | ✗ (`409 CONFIRMATION_CONFLICT`) |
| `GET /sessoes/{session_id}/eventos` | ✗ (`404`) | ✓ (eventos da própria sessão, sem dados de terceiros) | ✗ |
| `GET /apartamentos/{numero}/reservas` | ✓ (rota direta de auditoria/verificação) | ✓ | N/A (escopado a `{numero}`) |
| `GET /apartamentos/{numero}/visitantes` | ✓ (rota direta de auditoria/verificação) | ✓ | N/A (escopado a `{numero}`) |
| Tool `criar_reserva` (`taxa == 0`, ex.: `quadra`) | ✗ | ✓ (execução imediata sem confirmação) | ✗ (parâmetro `apartamento` omitido da assinatura da tool) |
| Tool `criar_reserva` (`taxa > 0`) / `autorizar_visitante` | ✗ | ✓ (pausa em `confirmacoes_pendentes`; efetiva apenas após `aprovado: true` em `/confirmacoes`) | ✗ (parâmetro `apartamento` omitido da assinatura da tool) |
| Tool `cancelar_reserva` | ✗ | ✓ (imediato, restrito a `WHERE codigo = ? AND apartamento = session.state['apartamento']`) | ✗ (retorna não encontrada sem vazar dono real) |

### Error Catalog

**Formato padrão de erro HTTP (`TD-07`):** `{"detail": "<mensagem legível>", "code": "<ERROR_CODE>"}`

| errorCode | HTTP | Trigger |
|-----------|------|---------|
| `SESSION_NOT_FOUND` | 404 | `{session_id}` não encontrado no `SqliteSessionService` em `/mensagens`, `/confirmacoes` ou `/eventos` |
| `APARTMENT_NOT_FOUND` | 404 | `apartamento` em `POST /sessoes` ou `{numero}` em `GET /apartamentos/{numero}/...` não consta em `dados/apartamentos.json` |
| `CONFIRMATION_CONFLICT` | 409 | `id` de confirmação inexistente, pertencente a outra sessão ou já respondido (`status != 'pendente'`) em `POST /sessoes/{session_id}/confirmacoes` |
| `VALIDATION_ERROR` | 422 | Payload JSON malformado, campo obrigatório ausente/vazio ou tipo estrito inválido (ex.: `aprovado` não booleano) |
| `AREA_UNAVAILABLE_ON_DATE` _(domínio/tool)_ | 200 | Conflito `sqlite3.IntegrityError` no índice `uq_reservas_area_data_ativa` durante criação ou aprovação simultânea de reserva; capturado pela tool e comunicado em `resposta` sem quebrar a requisição HTTP (`Garantia 5`) |

---

## Dependency Map

SI-01.1 (root — Infra: pacote `uv`, ambiente e estrutura `src/`)
├── SI-01.2 — depends on SI-01.1 (configuração e `aiosqlite` instalados antes do armazenamento SQLite e catálogo)
│   └── SI-01.4 — depends on SI-01.2 (repositórios SQLite e catálogo prontos antes das tools de reservas/visitantes e guardrails)
└── SI-01.3 — depends on SI-01.1 (`Settings` e `google-adk` prontos antes do indexador e `regulamento_agent`)
    └── SI-01.5 — depends on SI-01.3, SI-01.4 (`regulamento_agent`, tools e guardrails prontos antes do coordenador ADK e `AssistantService`)
        └── SI-01.6 — depends on SI-01.5 (`AssistantService` pronto antes das 6 rotas FastAPI e comandos CLI)
            └── SI-01.7 — depends on SI-01.6 (API HTTP e CLI completos antes da suíte E2E das 5 garantias e do `README.md`)

---

## Deliverables

- [ ] SI-01.1 — Infra: Configurar Pacote Python (`uv`), Ambiente e Estrutura de Módulos
- [ ] SI-01.2 — Implementar Armazenamento SQLite (`WAL`), Catálogo Imutável e Concorrência Atômica
- [ ] SI-01.3 — Implementar Indexador Seletivo do Regulamento e Especialista (`mode='single_turn'`)
- [ ] SI-01.4 — Implementar Tools de Reservas e Visitantes com `ToolContext`, Isolamento, HITL e Guardrails
- [ ] SI-01.5 — Construir Hierarquia Multiagente ADK, `SqliteSessionService` e Orquestrador de Sessões
- [ ] SI-01.6 — Expor Rotas HTTP FastAPI (6 Endpoints), Envelope de Erros e Comandos CLI (`uv`)
- [ ] SI-01.7 — Verificar as 5 Garantias End-to-End (15 Passos) e Documentar `README.md` Final

**Full test suites:**

- [ ] Backend tests pass (`uv run pytest`)
- [ ] E2E tests pass (`uv run pytest tests/test_five_guarantees_e2e.py`)
- [ ] Type/compilation checks pass (`uv run ruff check src tests`)
