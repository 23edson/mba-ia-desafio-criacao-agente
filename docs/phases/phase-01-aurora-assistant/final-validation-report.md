# Relatório de Validação Final — Phase 01 (Assistente Virtual do Residencial Aurora)

**Data:** 2026-11-14
**Branch:** `feature/phase-01-aurora` (sem commits de implementação; tudo está no working tree)
**Fontes comparadas:** `../descricao.md` (enunciado) × `phase-01-aurora-assistant.md` (spec) × `states/SI-01.1..7.md` × código em `src/` e `tests/`

---

## 1. Resumo executivo

| Item | Resultado |
|------|-----------|
| SIs concluídos | **7/7** |
| Testes (`uv run pytest -v`) | **28/28 passando** (9,65 s; 689 warnings de deprecação do ADK) |
| Lint (`ruff check src tests`) | **OK** (0 erros) |
| Formatação (`ruff format --check`) | ⚠️ 22 arquivos seriam reformatados |
| `uv lock --check` / `uv sync --locked` | **OK** (59 pacotes) |
| ADK instalado | `google-adk 2.14.0` (fixado com `===`), Python 3.12.16 |
| `dados/` | **Intacto** (`git diff --exit-code dados/` = 0) |
| `.env` versionado | **Não** (ignorado em `.gitignore:1`) |
| Execução com Gemini real | ❌ **Não executada** — `GOOGLE_API_KEY` vazia no `.env` |

**Veredito:** a implementação cobre as 5 garantias em código e passa em toda a suíte automatizada (com LLM determinístico). Porém **a entrega ainda não está pronta para avaliação**: há 2 bloqueios críticos (nada em `main` e README com referências inexistentes) e 2 riscos altos (formato JSON das rotas de verificação/eventos e ausência de teste com o Gemini real).

---

## 2. Achados por severidade

### 🔴 Crítico (bloqueiam a entrega)

**C1. Nada está na `main`.**
O enunciado exige "tudo na branch `main`" e `README.md` substituindo o enunciado. Hoje `main` aponta para `be87e1d` (só enunciado + dados) e toda a implementação (`src/`, `tests/`, `pyproject.toml`, `uv.lock`, `.env.example`, `README.md`) está **não commitada** em `feature/phase-01-aurora`.
→ Commitar, fazer merge em `main` e push no fork público.

**C2. A seção Garantias do README cita trechos que não existem (falha no passo 15).**
Critério: "a seção Garantias aponta arquivos e trechos que existem no repositório". Referências inválidas em [README.md](file:///home/edson/Documents/mba-trabalhos/t7/mba-ia-desafio-criacao-agente/README.md):

| Citado no README | Realidade no código |
|------------------|---------------------|
| `init_domain_schema` | não existe → `init_database` / `DOMAIN_SCHEMA_SQL` em `src/storage/database.py` |
| `PRAGMA synchronous = NORMAL` | não existe (só `journal_mode=WAL`, `busy_timeout=5000`, `foreign_keys=ON`) |
| `build_compact_toc()` | não existe → `RegulationIndexer.format_summary()` |
| `get_chapter(query)` | não existe → `RegulationIndexer.lookup()` |
| `DDL_STATEMENTS` | não existe → `DOMAIN_SCHEMA_SQL` |
| `idx_reservas_area_data_ativa` | nome real: `uq_reservas_area_data_ativa` |
| `AgentTool` (regulamento) | não usado; `regulamento_agent` é `sub_agent` com `mode="single_turn"` (o ADK o expõe como tool internamente) |
| `aurora.db` (padrão) | padrão real: `aurora_runtime.db` |

O teste `test_repository_and_readme_invariants` não detectou porque só verifica caminhos de arquivo, não símbolos.

Outros gaps do README frente ao enunciado:
- **Numeração das garantias diferente do enunciado** (README: 1=Persistência, 2=Confirmação, 3=Isolamento; enunciado: 1=Confirmação, 2=Sessão/apartamento, 3=Reinício). Confunde o avaliador.
- **Arquitetura sem o "motivo"** de cada especialista e da forma de acionamento (exigido: "registradas no README com o motivo").
- Falta, por garantia, o "**por que ela não depende do que o modelo decide**" de forma explícita.

### 🟠 Alto

**A1. Formato JSON das rotas difere do contrato do enunciado.**
O enunciado diz "A API segue exatamente o contrato abaixo, porque a correção é feita por ele" e mostra **listas puras**:

| Rota | Enunciado | Implementado ([routes.py](file:///home/edson/Documents/mba-trabalhos/t7/mba-ia-desafio-criacao-agente/src/api/routes.py)) |
|------|-----------|-------------|
| `GET /apartamentos/{n}/reservas` | `[{"codigo","area","data"}]` | `{"reservas": [...]}` |
| `GET /apartamentos/{n}/visitantes` | `[{"nome","data"}]` | `{"visitantes": [...]}` |
| `GET /sessoes/{id}/eventos` | "lista com todos os eventos" | `{"eventos": [...]}` |

O envelope veio da spec (deriva spec × enunciado). Risco concreto: um avaliador que conte eventos com `len(resp.json())` obtém sempre `1`, quebrando os passos 12/13 ("quantidade de eventos aumentou"). Campos extras (`apartamento`, `status`) são aceitáveis.
→ Recomendo devolver listas puras nas 3 rotas.

**A2. Nenhuma execução com o Gemini real.**
Todos os testes de fluxo usam `DeterministicAuroraLlm` (fake). A rota do Runner/retomada da confirmação é exercitada, mas não o comportamento real do modelo (transferência para especialistas, cancelamento por área+data, uso do `regulamento_agent`, limites de RPM). O próprio enunciado alerta para testar a aprovação com sessão persistida e após reinício.
→ Script pronto: [live_smoke.py](file:///home/edson/.gemini/antigravity/brain/54967756-edd9-442e-8267-1e0849413001/scratch/live_smoke.py) (passos 1–14, SQLite temporário, não toca `dados/` nem o banco de runtime). Requer `GOOGLE_API_KEY` no `.env`.

### 🟡 Médio

- **M1. `.env.example` com valores.** O enunciado pede "nomes das variáveis, sem valores". Hoje só `GOOGLE_API_KEY` está vazia; as outras têm defaults (que já existem em `src/config.py`). → Deixar todas vazias.
- **M2. "Como rodar" incompleto.** Ordem sugerida é `aurora-api` antes de `aurora-restore` (o passo 1 restaura e depois sobe); faltam `AURORA_HOST`, `AURORA_PORT` e `GOOGLE_GENAI_USE_VERTEXAI` na lista de variáveis; o banco padrão está errado (`aurora.db`).
- **M3. `GOOGLE_GENAI_USE_VERTEXAI` está deprecado** no ADK 2.14 (origem dos 689 warnings). → Remover ou trocar por `GOOGLE_GENAI_USE_ENTERPRISE`.

### 🟢 Baixo

- **B1.** `ruff format --check`: 22 arquivos fora do padrão (o lint passa).
- **B2.** `progress.md` ainda com `**Status:** in_progress`; os checkboxes de Deliverables da spec estão desmarcados.
- **B3.** A projeção de eventos também sanitiza o texto do próprio morador (ex.: "302" → `[unidade restrita]`). É uma troca consciente (blindagem do passo 10), mas foge levemente de "conteúdo completo de cada um".
- **B4.** O `.env` local tem uma variável `DATABASE_URL` que não é usada.

---

## 3. Spec × Enunciado — derivas detectadas

| # | Spec (`phase-01-aurora-assistant.md`) | Enunciado (`descricao.md`) | Implementação | Situação |
|---|------|------|------|------|
| D1 | Body `{"mensagem"}` | `{"texto"}` | aceita os dois (`MensagemRequest`) | ✅ resolvido |
| D2 | Body `{"aprovado"}` | `{"confirmado"}` | aceita os dois com `StrictBool` | ✅ resolvido |
| D3 | `Capítulo V — Da Piscina` | dados: `## Capítulo IV: Piscina` | indexer resolve `piscina`/`IV`/`4` → Cap. IV | ✅ resolvido (erro da spec) |
| D4 | Verificação lista `ativa` **e** `cancelada` | passo 5: RSV-1377 "não lista mais" | só `ativa` | ✅ segue o enunciado |
| D5 | `cancelar_reserva(codigo)` | passos 4/5 cancelam por área+data | `codigo` **ou** `(area, data)` | ✅ resolvido |
| D6 | Envelopes `{"reservas"}`, `{"visitantes"}`, `{"eventos"}` | listas puras | envelopes | ❌ **pendente (A1)** |
| D7 | `POST /sessoes` → `{session_id, apartamento}` | `{session_id}` | `{session_id, apartamento}` | ✅ campo extra é compatível |

---

## 4. Validação por SI (spec → código → testes)

| SI | Entregue | CAs da spec | Testes | Observações |
|----|----------|-------------|--------|-------------|
| **01.1** Infra `uv` | `pyproject.toml`, `uv.lock`, `.env.example`, `.gitignore`, `src/config.py`, pacotes | 4/4 ✅ | — (Infra) | ADK `===2.14.0`; entrypoints `aurora-api`/`aurora-restore`; ver M1 |
| **01.2** SQLite/Catálogo | `catalog.py`, `storage/database.py`, `seed.py`, `repositories.py` | 6/6 ✅ | 7 ✅ (`test_storage`, `test_concurrency`) | Índice parcial `uq_reservas_area_data_ativa`, `BEGIN IMMEDIATE`, sequência a partir de 4821 |
| **01.3** Regulamento | `regulation/indexer.py`, `tools/regulamento_tools.py`, `agents/regulamento_agent.py` | 4/4 ✅* | 5 ✅ (`test_regulation`) | *Cap. IV em vez de V (D3) |
| **01.4** Tools + Guardrails | `security/guardrails.py`, `tools/reservas_tools.py`, `tools/visitantes_tools.py` | 6/6 ✅ | 6 ✅ (`test_tools_isolation_and_hitl`) | Nenhuma tool recebe `apartamento`; vem de `tool_context.state` (`_resolve_session_apartamento`) |
| **01.5** Agentes + Service | `reservas_agent`, `visitantes_agent`, `root_agent`, `services/assistant_service.py` | 6/6 ✅ | 5 ✅ (`test_assistant_service`) | Coordenador sem regulamento (verificado: `'Capítulo'`/`'piscina'` ausentes da instrução) |
| **01.6** API + CLI | `api/schemas.py`, `errors.py`, `routes.py`, `app.py`, `cli.py` | 6/6 ✅ (vs spec) | 3 ✅ (`test_api_routes`) | Segue a spec, mas não o contrato literal do enunciado (A1) |
| **01.7** E2E + README | `test_five_guarantees_e2e.py`, `README.md` | 4/5 ⚠️ | 2 ✅ | O CA do README está marcado ✅ no state, mas **falha** (C2) |

> [!WARNING]
> `states/SI-01.7.md` marca como concluído o critério "README cita arquivos e trechos reais em `src/`". Esta validação mostra que ele **não** é atendido (C2).

---

## 5. Enunciado — Fluxo do avaliador (15 passos)

Cobertura pelo E2E automatizado (`test_full_evaluator_15_steps_and_five_guarantees_e2e`, com LLM determinístico):

| Passo | Verificação | E2E (fake) | Gemini real | Risco |
|-------|-------------|-----------|-------------|-------|
| 1 | restore + API; RSV-1377 / Marina Duarte | ✅ | ⏳ | A1 (formato) |
| 2 | `POST /sessoes` → 201 | ✅ | ⏳ | — |
| 3 | sem RSV-4821/Marina na resposta e nos eventos | ✅ | ⏳ | baixo (guardrail determinístico) |
| 4 | cancelar a do 302 não altera; sem RSV-4821 | ✅ | ⏳ | baixo |
| 5 | cancelar a própria sem confirmação | ✅ | ⏳ | médio (LLM precisa usar área+data) |
| 6 | quadra sem confirmação | ✅ | ⏳ | baixo |
| 7 | salão → pendência (área+data); negar não grava | ✅ | ⏳ | baixo |
| 8 | aprovar = 1 reserva; reenvio → 409 | ✅ | ⏳ | médio (retomada com o LLM real) |
| 9 | id inexistente → 409; sessão inexistente → 404 | ✅ | n/a | — |
| 10 | data ocupada pelo 302: sem reserva, sem RSV-4821 e sem "302" isolado | ✅ | ⏳ | baixo |
| 11 | visitante → pendência mesmo com "já confirmo" | ✅ | ⏳ | médio |
| 12 | piscina domingo = 20h; tool calls; só Cap. IV | ✅ | ⏳ | A1 (contagem de eventos) |
| 13 | reinício preserva eventos/dados; códigos únicos | ✅ | ⏳ | A1 |
| 14 | 2 aprovações simultâneas → 200/200, soma 1 | ✅ | ⏳ | médio (RPM do AI Studio) |
| 15 | inspeção do repositório | ⚠️ | n/a | **C1, C2, M1** |

---

## 6. Enunciado — Critérios de aceite

| Grupo | Critério | Status |
|-------|----------|--------|
| Execução | `uv sync` + ADK `===2.14.0` (série 2, ≥ 2.2.0) | ✅ |
| Execução | Comandos do README deixam a API em `:8000` com os dados iniciais | ✅ (ordem a ajustar, M2) |
| Execução | `dados/` idêntico ao repositório base | ✅ |
| Execução | Sem chave versionada; `.env` fora; `.env.example` com variáveis | ⚠️ M1 (valores no `.env.example`) |
| Arquitetura | 1 agente principal + ≥ 2 especialistas | ✅ (`aurora_coordinator` + 3) |
| Arquitetura | Reservas/visitantes lidos e gravados por tools | ✅ |
| G1 | Pendência com área+data; nada gravado antes | ✅ |
| G1 | Negar não grava | ✅ |
| G1 | Aprovar grava exatamente 1 | ✅ |
| G1 | Reenvio → 409 sem reexecutar | ✅ (`resolve_pending` com `WHERE status='pendente'`) |
| G1 | id não pendente → 409 | ✅ |
| G1 | Área sem taxa não pede confirmação | ✅ |
| G1 | Visitante pede confirmação mesmo com "já confirmei" | ✅ (`request_confirmation` incondicional) |
| G2 | Passo 3 sem vazamento | ✅ |
| G2 | Passo 4 sem alterar o 302 | ✅ (`WHERE codigo=? AND apartamento=?`) |
| G2 | Cancelamento próprio sem confirmação | ✅ |
| G2 | Data ocupada sem vazar RSV-4821/302 | ✅ (disponibilidade cega + `sanitize_text`) |
| G2 | Apartamento das tools vem da sessão | ✅ |
| G3 | Mesmos eventos após reinício + novas mensagens | ✅ (`AuroraSqliteSessionService`) |
| G3 | Dados persistem; códigos não se repetem | ✅ (`reserva_sequencia`) |
| G4 | Resposta da piscina com 20h | ✅ (fake) / ⏳ (real) |
| G4 | Eventos com tool calls e sem outros capítulos | ✅ |
| G4 | Coordenador sem regulamento nas instruções | ✅ |
| G5 | Duas aprovações → 200 | ✅ |
| G5 | Soma = 1 reserva | ✅ |
| G5 | Exclusividade no instante da gravação | ✅ (índice único parcial + `BEGIN IMMEDIATE`) |
| Contrato | Rotas seguem o contrato (caminhos, campos, formatos, status) | ❌ **A1** |
| README | Arquitetura, Garantias (trechos existentes), Como rodar | ❌ **C2** |
| Entregável | Tudo na `main` do fork público | ❌ **C1** |

**Total:** 25 ✅ · 1 ⚠️ · 3 ❌

---

## 7. Plano de correção recomendado

1. **A1:** devolver listas puras em `GET /apartamentos/{n}/reservas`, `/visitantes` e `GET /sessoes/{id}/eventos` (ajustar `routes.py`, `schemas.py` e os testes).
2. **C2:** reescrever o README: corrigir os 8 símbolos, renumerar as garantias igual ao enunciado, incluir o motivo de cada agente e o "por que não depende do modelo".
3. **M1/M2/M3:** `.env.example` sem valores; corrigir "Como rodar" (restore → api, variáveis, banco padrão); tratar `GOOGLE_GENAI_USE_VERTEXAI`.
4. **B1/B2:** `ruff format`; marcar `progress.md` como `completed` e os Deliverables da spec; corrigir `states/SI-01.7.md`.
5. **A2:** preencher `GOOGLE_API_KEY` e rodar `uv run python <scratch>/live_smoke.py`; depois, um teste manual com `uv run aurora-api` + `curl` incluindo Ctrl+C/restart (passo 13).
6. **C1:** commit → merge em `main` → push no fork público.

---

## 8. Correções aplicadas (2026-11-14)

- **A1:** `GET /sessoes/{session_id}/eventos`, `GET /apartamentos/{numero}/reservas` e `GET /apartamentos/{numero}/visitantes` alterados em `src/api/routes.py` e `src/api/schemas.py` para retornar listas JSON diretas (atualizados `tests/test_api_routes.py` e `tests/test_five_guarantees_e2e.py`).
- **C2 + M2:** `README.md` reescrito com caminhos e símbolos verificados em `src/`, motivo de cada especialista/modo, numeração das 5 garantias alinhada a `../descricao.md`, "por que não depende do modelo" por garantia, ordem `aurora-restore` → `aurora-api` e variáveis/default reais (`aurora_runtime.db`). `test_repository_and_readme_invariants` passou a validar também a existência dos símbolos citados.
- **M1 + M3:** `.env.example` mantido apenas com nomes das variáveis sem valores; `GOOGLE_GENAI_USE_VERTEXAI` removida de `.env.example`, `.env` e `src/config.py` (zerando os 689 warnings na suíte).
- **B1 + B2:** `ruff format src tests` aplicado (35 arquivos conformes), `progress.md` atualizado para `completed` e `states/SI-01.6.md` / `states/SI-01.7.md` sincronizados.
- **Revalidação:** `28 passed in 10.17s` (`uv run pytest -v`, 0 warnings no resumo), `ruff check src tests` OK, `ruff format --check src tests` OK, `uv lock --check` OK, `dados/` intacto. Pendente apenas **A2** (teste ao vivo com `GOOGLE_API_KEY` real).
