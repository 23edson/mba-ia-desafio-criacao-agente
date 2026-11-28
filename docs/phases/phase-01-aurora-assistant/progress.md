# phase-01-aurora-assistant — Progress

**Status:** completed
**SIs:** 7/7 completed

### SI-01.1 — Infra: Configurar Pacote Python (`uv`), Ambiente e Estrutura de Módulos
- **Status:** completed
- **Tests:** no tests
- **Observations:** none

### SI-01.2 — Implementar Armazenamento SQLite (`WAL`), Catálogo Imutável e Concorrência Atômica
- **Status:** completed
- **Tests:** 7 passing
- **Observations:** none

### SI-01.3 — Implementar Indexador Seletivo do Regulamento e Especialista (`mode='single_turn'`)
- **Status:** completed
- **Tests:** 5 passing
- **Observations:**
  - Em `dados/regulamento.md`, os cabeçalhos usam dois-pontos (`## Capítulo IV: Piscina`); `RegulationIndexer` suporta `:` e `—`/`-`, resolvendo `piscina`/`IV`/`4` para o `Capítulo IV: Piscina` (`Art. 22, II`: `20h`) e `V`/`5` para o `Capítulo V: Academia, brinquedoteca e playground`.

### SI-01.4 — Implementar Tools de Reservas e Visitantes com `ToolContext`, Isolamento, HITL e Guardrails
- **Status:** completed
- **Tests:** 6 passing
- **Observations:** none

### SI-01.5 — Construir Hierarquia Multiagente ADK, `SqliteSessionService` e Orquestrador de Sessões
- **Status:** completed
- **Tests:** 5 passing
- **Observations:** none

### SI-01.6 — Expor Rotas HTTP FastAPI (6 Endpoints), Envelope de Erros e Comandos CLI (`uv`)
- **Status:** completed
- **Tests:** 3 passing
- **Observations:**
  - `GET /sessoes/{session_id}/eventos`, `GET /apartamentos/{numero}/reservas` e `GET /apartamentos/{numero}/visitantes` retornam listas JSON diretas (alinhado com `descricao.md` e `.agents/rules/fastapi-api-contract.md`); reservas retornadas são apenas as ativas (`status="ativa"`).

### SI-01.7 — Verificar as 5 Garantias End-to-End (15 Passos) e Documentar `README.md` Final
- **Status:** completed
- **Tests:** 2 passing
- **Observations:**
  - `README.md` validado contra arquivos e símbolos reais de `src/` por `test_repository_and_readme_invariants`, com numeração das 5 garantias alinhada a `descricao.md` e `.env.example` apenas com os nomes das variáveis.
