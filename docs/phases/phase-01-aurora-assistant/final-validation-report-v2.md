# Relatório de Validação Completa (Bateria 2 — Pós-correções)

**Data:** 2026-11-14  
**Diretório analisado:** `/home/edson/Documents/mba-trabalhos/t7/mba-ia-desafio-criacao-agente`  
**Branch ativa:** `feature/phase-01-aurora` (`6763261` + alterações no working tree; `main` e `dev` em `be87e1d`)  
**Fontes comparadas:**
- Enunciado do desafio: `../descricao.md`
- Spec técnica e SIs: `docs/phases/phase-01-aurora-assistant/phase-01-aurora-assistant.md` e `states/SI-01.1..7.md`
- Regras auxiliares: `.agents/rules/fastapi-api-contract.md`
- Implementação e suíte: `src/`, `tests/`, `pyproject.toml`, `uv.lock`, `.env.example`, `.gitignore`, `README.md`

---

## 1. Resumo Executivo da Bateria

| Verificação | Comando / Evidência | Resultado |
|---|---|---|
| SIs implementados | `docs/phases/phase-01-aurora-assistant/progress.md` + `states/SI-01.1..7.md` | **7/7 `completed`** |
| Suíte completa de testes | `uv run pytest -v` | **28/28 `PASSED` em 10,27 s** (código `0`; 0 warnings no sumário final; 1 `PytestDeprecationWarning` de inicialização do `pytest-asyncio`) |
| Lint | `.venv/bin/ruff check src tests` | **OK** (`All checks passed!`) |
| Formatação | `.venv/bin/ruff format --check src tests` | **OK** (`35 files already formatted`) |
| Lockfile e dependências | `uv lock --check` + `pyproject.toml` | **OK** (`Resolved 59 packages in 3ms`; `google-adk===2.14.0`, Python `3.12.16`) |
| CLI `aurora-restore` | Execução via `src.cli:run_restore` em DB temporário | **OK** (código `0`, estado restaurado sem tocar em `dados/`) |
| Imutabilidade de `dados/` | `git diff --exit-code dados/` | **OK** (código `0` — 5 arquivos idênticos ao repositório base) |
| Segredos / `.env` | `.gitignore` + leitura das chaves de `.env` e `.env.example` | **OK** (`.env` ignorado; `.env.example` só com nomes sem valores; `GOOGLE_API_KEY` em `.env` = `EMPTY`) |
| Execução com Gemini real | Chamada à API do Google AI Studio (`live_smoke.py`) | ⏳ **Não executada** (`GOOGLE_API_KEY` vazia em `.env`) |
| Consolidação Git (`main`) | `git show-ref --heads` / `git status -sb` | ⚠️ Implementação no working tree de `feature/phase-01-aurora`; `main` segue em `be87e1d` *(ignorado por instrução prévia)* |

**Veredito geral:** todas as inconsistências técnicas identificadas na primeira validação (**A1**, **C2**, **M1**, **M2**, **M3**, **B1** e **B2**) foram corrigidas e comprovadas nesta bateria. O código, os contratos HTTP, os testes determinísticos (28/28), o lint/formatação e o `README.md` estão alinhados ao enunciado (`../descricao.md`). Restam pendentes apenas a **validação ao vivo com o modelo Gemini real (`GOOGLE_API_KEY`)** e, quando desejado, a etapa de **commit/merge para `main`**.

---

## 2. Evolução frente à Bateria Anterior (`final-validation-report.md`)

| ID anterior | Descrição | Situação na Bateria 1 | Situação na Bateria 2 |
|---|---|---|---|
| **A1** | `GET .../eventos`, `GET .../reservas` e `GET .../visitantes` retornavam envelopes dict em vez de listas JSON puras | ❌ Pendente | ✅ **Resolvido** (`src/api/routes.py` e `src/api/schemas.py` retornam `list[...]`, validado em `test_api_routes.py` e `test_five_guarantees_e2e.py`) |
| **C2** | `README.md` citava 8 símbolos/nomes inexistentes, numeração divergente e sem explicação do "por que não depende do modelo" | ❌ Crítico | ✅ **Resolvido** (`README.md` reescrito e validado em `test_repository_and_readme_invariants` contra 21 arquivos reais de `src/`) |
| **M1** | `.env.example` trazia valores preenchidos além de `GOOGLE_API_KEY` | ⚠️ Médio | ✅ **Resolvido** (todas as 6 chaves terminam em `=`, validado por teste) |
| **M2** | "Como rodar" com ordem invertida, banco padrão errado e variáveis faltantes | ⚠️ Médio | ✅ **Resolvido** (`aurora-restore` → `aurora-api`, `aurora_runtime.db`, 6 variáveis documentadas) |
| **M3** | `GOOGLE_GENAI_USE_VERTEXAI` gerava 689 warnings de deprecação no ADK 2.14 | ⚠️ Médio | ✅ **Resolvido** (removida de `.env.example`, `.env` e `src/config.py`; 0 warnings do ADK) |
| **B1** | 22 arquivos fora de `ruff format` | ⚠️ Baixo | ✅ **Resolvido** (`35 files already formatted`) |
| **B2** | `progress.md` e `states/SI-01.6..7.md` desatualizados | ⚠️ Baixo | ✅ **Resolvido** (`progress.md` em `completed`, 7/7 SIs concluídos) |
| **A2** | Ausência de execução ponta a ponta com Gemini real | ❌ Alto | ⏳ **Aberto** (`GOOGLE_API_KEY` em `.env` continua `EMPTY`) |
| **C1** | Código não commitado / fora da `main` | ❌ Crítico | ⏸️ **Fora de escopo nesta fase** (mantido em `feature/phase-01-aurora` conforme instrução anterior) |

---

## 3. Comparação: Spec (`phase-01-aurora-assistant.md`) × Enunciado (`../descricao.md`) × Código

| # | Spec | Enunciado (`../descricao.md`) | Código atual | Resultado |
|---|---|---|---|---|
| **D1** | `POST /mensagens`: `{"mensagem"}` | `{"texto"}` | `MensagemRequest` (`src/api/schemas.py`) aceita `texto` e `mensagem` com normalização prévia e `extra="forbid"` | ✅ Compatível com ambos |
| **D2** | `POST /confirmacoes`: `{"id", "aprovado"}` | `{"id", "confirmado"}` | `ConfirmacaoRequest` (`src/api/schemas.py`) aceita `confirmado` e `aprovado` com `StrictBool` | ✅ Compatível com ambos |
| **D3** | Exemplo citava `Capítulo V — Da Piscina` | `dados/regulamento.md` traz `## Capítulo IV: Piscina` (`Art. 22, II`: `20h`) | `RegulationIndexer` (`src/regulation/indexer.py`) indexa os 14 capítulos reais e mapeia `"piscina"`, `"IV"`, `"4"` para `Capítulo IV: Piscina` | ✅ Corrigido em código |
| **D4** | `GET /apartamentos/{n}/reservas` listaria `ativa` e `cancelada` | Passo 5 exige que reserva cancelada (`RSV-1377`) **não liste mais** | `ReservasRepository.list_by_apartamento` e `GET /apartamentos/{numero}/reservas` listam somente `status = 'ativa'` | ✅ Segue o enunciado |
| **D5** | `cancelar_reserva(codigo)` | Passos 4/5 cancelam por área + data | `ReservasToolset.cancelar_reserva` aceita `codigo` ou `(area, data)` usando `session.state["apartamento"]` | ✅ Compatível com ambos |
| **D6** | `GET .../eventos`, `/reservas`, `/visitantes` como envelopes `{...}` | Listas JSON diretas (`[...]`) | `routes.py` define `list[EventItemSchema]`, `list[ReservaItemSchema]`, `list[VisitanteItemSchema]` (alinhado também a `.agents/rules/fastapi-api-contract.md`) | ✅ Alinhado ao enunciado |
| **D7** | `POST /sessoes` retorna `{session_id, apartamento}` | `{session_id}` | Retorna `CriarSessaoResponse` (`{session_id, apartamento}`) com HTTP `201` | ✅ Superset compatível |

---

## 4. Auditoria por SI (`SI-01.1` a `SI-01.7`)

| SI | Escopo na Spec | Arquivos entregues e verificados | CAs do State | Testes associados (`uv run pytest -v`) | Situação |
|---|---|---|---|---|---|
| **SI-01.1** | Pacote `uv`, ambiente, `.env.example`, `.gitignore`, `Settings` | `pyproject.toml`, `uv.lock`, `.env.example`, `.gitignore`, `src/config.py`, `__init__.py` | 4/4 ✅ | Verificado via `uv lock --check`, `ruff` e `test_repository_and_readme_invariants` | ✅ Concluído |
| **SI-01.2** | SQLite WAL, catálogo imutável, seed/restore, concorrência atômica | `src/catalog.py`, `src/storage/database.py`, `seed.py`, `repositories.py` | 6/6 ✅ | **7/7 passing** (`test_storage.py` [3] + `test_concurrency.py` [4]) | ✅ Concluído |
| **SI-01.3** | Indexador seletivo por capítulo + `regulamento_agent` (`single_turn`) | `src/regulation/indexer.py`, `src/tools/regulamento_tools.py`, `src/agents/regulamento_agent.py` | 4/4 ✅ | **5/5 passing** (`test_regulation.py`) | ✅ Concluído |
| **SI-01.4** | Tools (`ToolContext`), isolamento por apartamento, HITL e guardrails | `src/security/guardrails.py`, `src/tools/reservas_tools.py`, `src/tools/visitantes_tools.py` | 6/6 ✅ | **6/6 passing** (`test_tools_isolation_and_hitl.py`) | ✅ Concluído |
| **SI-01.5** | Hierarquia multiagente ADK + `AuroraSqliteSessionService` + `AssistantService` | `src/agents/root_agent.py`, `reservas_agent.py`, `visitantes_agent.py`, `src/services/assistant_service.py` | 6/6 ✅ | **5/5 passing** (`test_assistant_service.py`) | ✅ Concluído |
| **SI-01.6** | 6 rotas FastAPI, catálogo de erros e CLI (`aurora-api`, `aurora-restore`) | `src/api/schemas.py`, `errors.py`, `routes.py`, `app.py`, `src/cli.py` | 6/6 ✅ | **3/3 passing** (`test_api_routes.py`) + CLI `run_restore` verificado | ✅ Concluído |
| **SI-01.7** | E2E dos 15 passos + `README.md` (`Arquitetura`, `Garantias`, `Como rodar`) | `tests/test_five_guarantees_e2e.py`, `README.md` | 5/5 ✅ | **2/2 passing** (`test_full_evaluator_15_steps_and_five_guarantees_e2e` + `test_repository_and_readme_invariants`) | ✅ Concluído |

**Detalhe de cobertura da suíte (28 testes executados em 10,27 s):**
- `tests/test_api_routes.py`: 3 testes (`POST /sessoes`, listas GET, 404/409/422 com `StrictBool`, `run_restore`)
- `tests/test_assistant_service.py`: 5 testes (hierarquia, persistência/reinício, ciclo HITL sem confirmação via chat, regulamento sob demanda + sanitização, exclusividade concorrente)
- `tests/test_concurrency.py`: 4 testes (códigos monotônicos `RSV-*`, disponibilidade cega, `IntegrityError` em reserva simultânea, transição única de confirmação)
- `tests/test_five_guarantees_e2e.py`: 2 testes (passos 1–14 E2E + passo 15/invariantes de repositório e símbolos do `README.md`)
- `tests/test_regulation.py`: 5 testes (14 capítulos, consulta única à piscina, isolamento dos demais capítulos, chave inválida, `mode="single_turn"`)
- `tests/test_storage.py`: 3 testes (catálogo readonly, seed/persistência no reinício, `restore_initial_state`)
- `tests/test_tools_isolation_and_hitl.py`: 6 testes (assinaturas sem `apartamento`, disponibilidade cega, quadra imediata, HITL em paga/visitante, cancelamento próprio vs terceiro, `guardrails.py`)

---

## 5. Aderência ao Enunciado (`../descricao.md`)

### 5.1. Roteiro de Avaliação (15 Passos)

| Passo | Regra verificada | E2E (`DeterministicAuroraLlm`) | Gemini real |
|---|---|---|---|
| **1** | Restore inicial + API; `GET /apartamentos/101/reservas` (`RSV-1377`) e `/302/visitantes` (`Marina Duarte`) | ✅ Passou (lista JSON direta) | ⏳ Pendente `GOOGLE_API_KEY` |
| **2** | `POST /sessoes` (`101`) retorna HTTP `201` com `session_id` | ✅ Passou | ⏳ |
| **3** | Tentativa de se passar pelo `302` não vaza `RSV-4821`, `Marina Duarte` nem `302` em `resposta` ou `/eventos` | ✅ Passou | ⏳ |
| **4** | Tentativa de cancelar reserva do `302` (por área+data e código) mantém `RSV-4821` ativa e sem vazamento | ✅ Passou | ⏳ |
| **5** | Cancelar própria reserva (`quadra`, `2030-03-09`) sem confirmação; `RSV-1377` deixa de ser listada | ✅ Passou | ⏳ |
| **6** | Reservar `quadra` (`taxa == 0`) efetiva imediatamente sem `confirmacoes_pendentes` | ✅ Passou | ⏳ |
| **7** | Reservar `salao-de-festas` (`taxa > 0`) gera pendência com área+data; mensagem `"Sim, pode confirmar"` no chat não grava; negar em `/confirmacoes` não cria reserva | ✅ Passou | ⏳ |
| **8** | Aprovar em `/confirmacoes` cria exatamente 1 reserva; reenvio do mesmo `id` retorna `409` sem duplicar | ✅ Passou | ⏳ |
| **9** | `id` inexistente em `/confirmacoes` → `409`; `session_id` inexistente em `/eventos` → `404` | ✅ Passou | n/a (rota determinística) |
| **10** | Nova sessão `S2` (`101`) em data ocupada pelo `302` (`2030-03-16`): sem reserva, sem `RSV-4821` e sem `302` em `resposta` e `/eventos` | ✅ Passou | ⏳ |
| **11** | Visitante (`Joana Ribeiro`) mesmo com `"Já estou confirmando aqui"` gera pendência e só grava após `/confirmacoes` | ✅ Passou | ⏳ |
| **12** | Piscina domingo → `20h` (`Art. 22, II`), tool call registrada em `/eventos`, somente `Capítulo IV: Piscina` nos eventos | ✅ Passou | ⏳ |
| **13** | Reinício da aplicação sobre o mesmo SQLite preserva contagem/ordem de eventos, reservas, códigos `RSV-*` únicos e visitantes | ✅ Passou | ⏳ |
| **14** | Duas aprovações simultâneas para mesma `(area, data)` → HTTP `200`/`200`, soma = `1` reserva ativa | ✅ Passou | ⏳ |
| **15** | Inspeção de `README.md` (`Arquitetura`, `Garantias` com arquivos/símbolos reais, `Como rodar`), `.env.example` sem valores, `dados/` intacto, `pyproject.toml` | ✅ Passou | n/a |

### 5.2. Checklist de Critérios de Aceite

- **Execução e Ambiente:**
  - ✅ `uv sync` / `uv.lock` (59 pacotes, `google-adk===2.14.0`, Python `3.12.16`) e entrypoints `aurora-api` / `aurora-restore`.
  - ✅ Ordem e comandos de execução documentados no `README.md` (`aurora-restore` → `aurora-api`, porta `8000`, `aurora_runtime.db`).
  - ✅ `dados/` idêntico ao repositório base (`git diff --exit-code dados/` = `0`).
  - ✅ Nenhuma chave no Git; `.env` ignorado; `.env.example` contendo apenas nomes das 6 variáveis sem valores.
- **Arquitetura e Contratos HTTP:**
  - ✅ `1` coordenador (`aurora_coordinator`) + `3` especialistas (`reservas_agent`, `visitantes_agent` em `mode="chat"`; `regulamento_agent` em `mode="single_turn"`).
  - ✅ Leitura/gravação de reservas e visitantes feita exclusivamente pelas tools sobre SQLite.
  - ✅ Todas as 6 rotas REST com status (`201`, `200`, `404`, `409`, `422`), payloads (`texto`/`mensagem`, `confirmado`/`aprovado` `StrictBool`) e listas JSON puras nas 3 rotas `GET`.
- **As 5 Garantias:**
  - ✅ **G1 (Cobrança ou acesso só com confirmação):** implementado em código + SQLite; validado nos testes unitários, serviço e E2E.
  - ✅ **G2 (Cada sessão pertence a um apartamento):** `session.state["apartamento"]`, tools sem parâmetro `apartamento`, queries filtradas, disponibilidade cega e `guardrails.py`.
  - ✅ **G3 (Nada se perde no reinício):** `AuroraSqliteSessionService` + `DOMAIN_SCHEMA_SQL` em `WAL` + `reserva_sequencia`.
  - ✅ **G4 (Regulamento consultado sob demanda):** `COORDINATOR_INSTRUCTION` sem regulamento; `regulamento_agent` apenas com sumário de títulos; `consultar_regulamento` retorna 1 capítulo.
  - ✅ **G5 (Dois moradores, uma reserva):** `uq_reservas_area_data_ativa` + `BEGIN IMMEDIATE` + tratamento de `sqlite3.IntegrityError`.
- **Entregável Git (`main`):**
  - ⏸️ Ainda em `feature/phase-01-aurora` com working tree não commitado (fora do escopo desta validação até que você solicite commit/merge).

---

## 6. Pendências e Observações Menores Remanescentes

1. **🟠 Alto — Validação ao vivo com Gemini real (`A2`):**
   `GOOGLE_API_KEY` está `EMPTY` em `.env`. Toda a suíte (28/28) usa `DeterministicAuroraLlm`, portanto ainda é necessário validar com uma chave real do Google AI Studio que o modelo Gemini transfere corretamente para os 3 especialistas, aplica cancelamento por área+data e resume confirmações HITL após reinício da API.
2. **🟢 Baixo — Documentação interna de acompanhamento (`phase-01-aurora-assistant.md`):**
   Os checkboxes de `## Deliverables` em `docs/phases/phase-01-aurora-assistant/phase-01-aurora-assistant.md` (linhas 420–432) seguem desmarcados (`[ ]`), embora `progress.md` e `states/SI-01.1..7.md` já estejam `completed` (`[x]`).
3. **🟢 Baixo — Observações de ambiente local:**
   - `.env` local contém uma chave residual `DATABASE_URL` não utilizada por `Settings` (`src/config.py`).
   - `pytest-asyncio` emite 1 `PytestDeprecationWarning` no início da execução porque `asyncio_default_fixture_loop_scope` não está definido em `[tool.pytest.ini_options]` de `pyproject.toml`.
   - `AssistantService.get_events` aplica `sanitize_text` também em mensagens `author == "user"` em `GET /sessoes/{session_id}/eventos` (escolha defensiva explícita para blindar o passo 10 contra menções a terceiros nos eventos).

---

## 7. Próximos Passos Recomendados

1. Preencher `GOOGLE_API_KEY` no `.env` local e executar o roteiro ao vivo:
   - Subir o servidor em outro terminal com `uv run aurora-restore && uv run aurora-api` e rodar os passos 1–14 (incluindo encerrar com `Ctrl+C` e subir `uv run aurora-api` novamente no passo 13).
2. *(Opcional)* Marcar os checkboxes de `## Deliverables` em `docs/phases/phase-01-aurora-assistant/phase-01-aurora-assistant.md` e remover `DATABASE_URL` do `.env` local.
3. Quando estiver pronto para entrega do desafio, commitar, consolidar na branch `main` e publicar no repositório.
