---
libs:
  "google-adk":
    version: "===2.14.0"
    context7_id: "/google/adk-python/v2.6.1"
    fetched_at: "2026-11-07T18:14:25-03:00"
  "aiosqlite":
    version: "==0.22.1"
    context7_id: "/omnilib/aiosqlite"
    fetched_at: "2026-11-07T18:14:28-03:00"
  "fastapi":
    version: "==0.162.2"
    context7_id: "/websites/fastapi_tiangolo"
    fetched_at: "2026-11-07T18:14:30-03:00"
  "pydantic":
    version: "==2.14.3"
    context7_id: "/pydantic/pydantic/v2.14.1"
    fetched_at: "2026-11-07T18:14:33-03:00"
  "google-genai":
    version: "==2.34.0"
    context7_id: "/websites/deepwiki_googleapis_python-genai"
    fetched_at: "2026-11-07T18:14:36-03:00"
  "pytest":
    version: ">=9.0"
    context7_id: "/pytest-dev/pytest"
    fetched_at: "2026-11-07T18:14:39-03:00"
  "httpx":
    version: "==0.28.1"
    context7_id: "/encode/httpx/0.28.1"
    fetched_at: "2026-11-07T18:14:42-03:00"
  "ruff":
    version: ">=0.16"
    context7_id: "/astral-sh/ruff"
    fetched_at: "2026-11-07T18:14:45-03:00"
sources_mtime:
  docs/decisions/technical-decisions-aurora-assistant.md: "2026-11-07 18:12:18.731668279 -0300"
---

# Library References Cache

### google-adk

- **Hierarquia híbrida `sub_agents` (`mode='chat'` + `mode='single_turn'`):**
  - Agentes `LlmAgent` sem `mode` explícito (ou `mode='chat'`) adicionados em `sub_agents=[...]` atuam como alvos de transferência conversacional (`transfer_to_agent`), mantendo todos os eventos e interrupções `adk_request_confirmation` na linha principal de `session.events` com `event.author == specialist.name`.
  - Agentes `LlmAgent(..., mode="single_turn")` adicionados em `sub_agents=[...]` são expostos ao agente pai como uma tool de turno único (`_SingleTurnAgentTool`), compartilhando o mesmo objeto `session` da invocação e devolvendo o controle conversacional automaticamente ao coordenador.
- **Confirmação HITL nativa (`ToolConfirmation`):**
  - Dentro de uma tool (`def minha_tool(..., tool_context: ToolContext)`), inspeciona-se `tool_context.tool_confirmation`:
    - Na 1ª chamada (`tool_context.tool_confirmation is None`), invoca-se `tool_context.request_confirmation(hint="...", payload={...})` e retorna-se status pendente sem efetivar escrita. O ADK emite um evento `FunctionCall` sintético `adk_request_confirmation` (`REQUEST_CONFIRMATION_FUNCTION_CALL_NAME`) cujo `id` é o identificador da interrupção.
    - Para responder via `Runner.run_async`, envia-se `types.Content(role="user", parts=[types.Part(function_response=types.FunctionResponse(id=confirmation_id, name="adk_request_confirmation", response={"confirmed": bool}))])`.
    - Na retomada, se `confirmed=True`, a tool original é reexecutada com `tool_context.tool_confirmation.confirmed == True`; se `confirmed=False`, o ADK injeta resposta de rejeição sem executar a escrita.
- **Persistência de sessões (`SqliteSessionService`):**
  - `from google.adk.sessions.sqlite_session_service import SqliteSessionService` persiste `sessions`, `events`, `app_states` e `user_states` em SQLite local via `aiosqlite`, suportando `create_session(app_name=..., user_id=..., state={"apartamento": numero})` e recuperação integral após reinício do processo.

### aiosqlite

- **Conexão assíncrona, `row_factory` e transações explícitas:**
  - `async with aiosqlite.connect(db_path) as db:` com `db.row_factory = aiosqlite.Row` permite acesso por nome de coluna.
  - Configurar `PRAGMA journal_mode=WAL;`, `PRAGMA busy_timeout=5000;` e `PRAGMA foreign_keys=ON;` ao abrir conexão.
  - Para atomicidade sob concorrência (`Garantia 5`), iniciar transação explícita de escrita com `await db.execute("BEGIN IMMEDIATE")`, executar validação/sequência + `INSERT` sob índice `CREATE UNIQUE INDEX ... ON reservas(area, data) WHERE status = 'ativa'`, chamar `await db.commit()` em caso de sucesso e `await db.rollback()` no bloco `except sqlite3.IntegrityError`.

### fastapi

- **Lifespan e Tratamento Padronizado de Exceções:**
  - Usar `@asynccontextmanager async def lifespan(app: FastAPI):` para inicializar banco/seed de domínio (sem alterar `dados/`), indexador de `regulamento.md` e `SqliteSessionService` + `Runner` antes do `yield`, liberando recursos no encerramento.
  - Registrar `@app.exception_handler(...)` retornando `JSONResponse(status_code=..., content={"detail": ..., "code": ...})` para mapear exceções de domínio (`SessionNotFoundError` → `404`, `ConfirmationConflictError` → `409`, `ApartmentNotFoundError` → `404`/`422`) de forma uniforme em todas as rotas.

### pydantic

- **Validação estrita e modelos HTTP v2 (`pydantic==2.14.3`):**
  - Utilizar `BaseModel`, `ConfigDict(extra="forbid")` e `Field(..., strict=True)` (especialmente em `aprovado: bool = Field(strict=True)` no payload de `POST /sessoes/{session_id}/confirmacoes`, evitando coerção indevida de strings como `"sim"` ou inteiros para booleano).
  - Serializar modelos de resposta com tipagem explícita para geração precisa do contrato OpenAPI.

### google-genai

- **Construção de `Content`, `Part`, `FunctionCall` e `FunctionResponse`:**
  - `from google.genai import types` fornece `types.Content(role="user", parts=[types.Part.from_text(text=mensagem)])` para mensagens de chat e `types.Part(function_response=types.FunctionResponse(id=conf_id, name="adk_request_confirmation", response={"confirmed": aprovado}))` para retomada determinística de confirmações.
  - Na projeção de eventos (`GET /sessoes/{session_id}/eventos`), inspecionar `event.content.parts` extraindo `part.text`, `part.function_call` (`id`, `name`, `args`) e `part.function_response` (`id`, `name`, `response`).

### pytest

- **Fixtures isoladas (`tmp_path`, `monkeypatch`) e testes assíncronos:**
  - Usar `tmp_path` para criar bancos SQLite temporários isolados por teste (garantindo zero interferência entre testes e preservando `dados/` imutável) e `monkeypatch.setenv(...)` para injetar configurações de ambiente em cada cenário.
  - Combinar com `pytest-asyncio` (`asyncio_mode = "auto"`) para testar corrotinas, repositórios `aiosqlite` e aprovações concorrentes via `asyncio.gather`.

### httpx

- **Testes ASGI diretos com `AsyncClient` + `ASGITransport` (`httpx==0.28.1`):**
  - Utilizar `transport = httpx.ASGITransport(app=app)` com `async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:` para exercitar as 6 rotas FastAPI em memória de forma assíncrona, inclusive disparando `await asyncio.gather(client.post(...), client.post(...))` para validar atomicidade em concorrência (`Garantia 5`).

### ruff

- **Configuração em `pyproject.toml` para Python 3.12:**
  - Configurar `[tool.ruff]` com `target-version = "py312"` e `line-length = 100`, e `[tool.ruff.lint]` com `select = ["E", "F", "I", "UP", "B"]` para lint e formatação rápida via `uv run ruff check` e `uv run ruff format`.

