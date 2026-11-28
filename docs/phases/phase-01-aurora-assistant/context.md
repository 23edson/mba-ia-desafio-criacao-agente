---
kind: phase
name: phase-01-aurora-assistant
sources_mtime:
  docs/project-plan.md: "2026-11-07 17:37:39.211759770 -0300"
  docs/decisions/technical-decisions-aurora-assistant.md: "2026-11-07 18:12:18.731668279 -0300"
---

# phase-01-aurora-assistant — Context

## Scope

**Phase name:** Assistente Virtual do Residencial Aurora

**Capabilities** (literal, `docs/project-plan.md`):

- Configuração do pacote Python 3.12+ com `uv`, variáveis de ambiente seguras (`.env.example`), comando CLI para subir a API em `http://localhost:8000` e comando CLI para restaurar reservas e visitantes a partir de `dados/` sem modificar os arquivos originais
- Camada de armazenamento persistente para reservas e visitantes com geração de códigos únicos de reserva que jamais se repetem (inclusive após cancelamento) e rotas diretas de verificação `GET /apartamentos/{numero}/reservas` e `GET /apartamentos/{numero}/visitantes`
- Arquitetura multiagente no Google ADK composta por um agente principal e pelo menos dois especialistas, com leitura e gravação de reservas e visitantes realizadas exclusivamente por tools
- Garantia 1 (confirmação pelo sistema): pausa para confirmação pendente (`confirmacoes_pendentes` com `id`, `acao` e `detalhes`) apenas em ações que geram cobrança (`taxa > 0`) ou liberam acesso de visitante, execução imediata sem confirmação para áreas gratuitas (`taxa == 0`) e cancelamentos próprios, aprovação/negação exclusivamente via `POST /sessoes/{session_id}/confirmacoes` e retorno `409` para `id` inexistente ou já respondido
- Garantia 2 (isolamento por apartamento): vínculo único do apartamento em `POST /sessoes` no estado da sessão, uso obrigatório do apartamento da sessão pelas tools (impedindo prompt injection) e bloqueio total de alteração ou vazamento de códigos, visitantes ou número de apartamento de terceiros nas respostas e nos eventos da sessão
- Garantia 3 (persistência no reinício): preservação integral de sessões, eventos (`GET /sessoes/{session_id}/eventos`), confirmações pendentes, reservas, cancelamentos e visitantes após reinício do processo da API
- Garantia 4 (regulamento consultado sob demanda): agente principal sem o regulamento nas instruções e mecanismo de consulta a `dados/regulamento.md` que retorna estritamente o capítulo/trecho pertinente à pergunta, sem registrar outros capítulos nos eventos da sessão
- Garantia 5 (exclusividade em concorrência): garantia atômica no instante da gravação impedindo duas reservas ativas para a mesma área e data sob aprovações simultâneas, respondendo `200` em ambas as requisições e efetivando apenas uma reserva
- Contrato completo da API HTTP (`POST /sessoes` com `201`, `POST /sessoes/{session_id}/mensagens`, `POST /sessoes/{session_id}/confirmacoes`, `GET /sessoes/{session_id}/eventos` e `404` para sessão inexistente), suíte de verificação das garantias e `README.md` final com `Arquitetura`, `Garantias` e `Como rodar`

**Out of scope:** Interface visual; autenticação real além do apartamento informado na criação da sessão; pagamento e estorno; regras de antecedência, datas passadas, horários de uso e capacidade nas reservas; deploy em nuvem.

**Deliverables:** API funcional em `http://localhost:8000`, comandos de subida e restauração, assistente multiagente Google ADK cumprindo as 5 garantias nos 15 passos do avaliador e `README.md` completo na raiz.

**Affected subprojects:**

- `.` (`src/`) — no specific note

**Deferred subprojects:** _None._

**Sequencing notes:** _None._

**Neighbors (for boundary detection only):**

- **Phase 00:** _No phase 00 defined._
- **Phase 02:** _No phase 02 defined._

## Decisions Index

| Ref | Source | Scope | Topic | Status | Decision | Libraries |
|-----|--------|-------|-------|--------|----------|-----------|
| aurora-assistant/TD-01 | phase | Backend | Topologia Multiagente e Roteamento no Google ADK | decided | B | google-adk |
| aurora-assistant/TD-02 | phase | Backend | Mecanismo de Confirmação HITL e Controle de Estado 409 | decided | A | google-adk, aiosqlite |
| aurora-assistant/TD-03 | phase | Backend | Motor de Persistência para Sessões ADK e Domínio | decided | A | google-adk, aiosqlite |
| aurora-assistant/TD-04 | phase | Backend | Controle Atômico de Concorrência em Reservas | decided | A | aiosqlite |
| aurora-assistant/TD-05 | phase | Backend | Isolamento por Apartamento e Blindagem de Eventos | decided | A | google-adk |
| aurora-assistant/TD-06 | phase | Backend | Consulta Seletiva ao Regulamento Sob Demanda | decided | A | — |
| aurora-assistant/TD-07 | phase | Backend | Contrato HTTP, Padrão de Erros e Seleção de Modelo Gemini | decided | A | fastapi, pydantic, google-genai |
| aurora-assistant/TD-08 | phase | Repo-wide | Entrypoints CLI com uv e Ferramental de Qualidade e Testes | decided | A | pytest, httpx, ruff |

_Source files:_

- aurora-assistant — `docs/decisions/technical-decisions-aurora-assistant.md` (scope_type: phase, related_phases: [1])

## Capability Coverage

| Capability (from project-plan.md) | Covered by |
|-----------------------------------|------------|
| Configuração do pacote Python 3.12+ com `uv`, variáveis de ambiente seguras (`.env.example`), comando CLI para subir a API em `http://localhost:8000` e comando CLI para restaurar reservas e visitantes a partir de `dados/` sem modificar os arquivos originais | aurora-assistant/TD-08 |
| Camada de armazenamento persistente para reservas e visitantes com geração de códigos únicos de reserva que jamais se repetem (inclusive após cancelamento) e rotas diretas de verificação `GET /apartamentos/{numero}/reservas` e `GET /apartamentos/{numero}/visitantes` | aurora-assistant/TD-03 |
| Arquitetura multiagente no Google ADK composta por um agente principal e pelo menos dois especialistas, com leitura e gravação de reservas e visitantes realizadas exclusivamente por tools | aurora-assistant/TD-01 |
| Garantia 1 (confirmação pelo sistema): pausa para confirmação pendente (`confirmacoes_pendentes` com `id`, `acao` e `detalhes`) apenas em ações que geram cobrança (`taxa > 0`) ou liberam acesso de visitante, execução imediata sem confirmação para áreas gratuitas (`taxa == 0`) e cancelamentos próprios, aprovação/negação exclusivamente via `POST /sessoes/{session_id}/confirmacoes` e retorno `409` para `id` inexistente ou já respondido | aurora-assistant/TD-02 |
| Garantia 2 (isolamento por apartamento): vínculo único do apartamento em `POST /sessoes` no estado da sessão, uso obrigatório do apartamento da sessão pelas tools (impedindo prompt injection) e bloqueio total de alteração ou vazamento de códigos, visitantes ou número de apartamento de terceiros nas respostas e nos eventos da sessão | aurora-assistant/TD-05 |
| Garantia 3 (persistência no reinício): preservação integral de sessões, eventos (`GET /sessoes/{session_id}/eventos`), confirmações pendentes, reservas, cancelamentos e visitantes após reinício do processo da API | aurora-assistant/TD-03 |
| Garantia 4 (regulamento consultado sob demanda): agente principal sem o regulamento nas instruções e mecanismo de consulta a `dados/regulamento.md` que retorna estritamente o capítulo/trecho pertinente à pergunta, sem registrar outros capítulos nos eventos da sessão | aurora-assistant/TD-06 |
| Garantia 5 (exclusividade em concorrência): garantia atômica no instante da gravação impedindo duas reservas ativas para a mesma área e data sob aprovações simultâneas, respondendo `200` em ambas as requisições e efetivando apenas uma reserva | aurora-assistant/TD-04 |
| Contrato completo da API HTTP (`POST /sessoes` com `201`, `POST /sessoes/{session_id}/mensagens`, `POST /sessoes/{session_id}/confirmacoes`, `GET /sessoes/{session_id}/eventos` e `404` para sessão inexistente), suíte de verificação das garantias e `README.md` final com `Arquitetura`, `Garantias` e `Como rodar` | aurora-assistant/TD-07 |

## Decisions Detail

### aurora-assistant/TD-01

**Recommendation:** Garante roteamento direto de `adk_request_confirmation` por `event.author` nos especialistas transacionais (`reservas_agent` e `visitantes_agent` em `mode='chat'`) enquanto devolve o controle automaticamente ao coordenador após consultas somente leitura em `regulamento_agent` (`mode='single_turn'`), mantendo todos os eventos auditáveis na mesma sessão persistida (sendo Option A uma alternativa igualmente segura caso se prefira modo único).
**Libraries:** google-adk

### aurora-assistant/TD-02

**Recommendation:** Combina o mecanismo HITL oficial do `google-adk===2.14.0` com transição de estado atômica no banco para garantir payload `{id, acao, detalhes}` estável, bloqueio absoluto de confirmação via texto no chat e resposta `409` à prova de repetição ou troca de sessão.
**Libraries:** google-adk, aiosqlite

### aurora-assistant/TD-03

**Recommendation:** Aproveita `SqliteSessionService` e `aiosqlite` já presentes no `uv.lock` para persistir sessões, eventos, confirmações e dados de domínio com códigos `RSV-*` monotônicos sem exigir Docker ou modificar `dados/`.
**Libraries:** google-adk, aiosqlite

### aurora-assistant/TD-04

**Recommendation:** Impõe a exclusividade de `(area, data)` diretamente na engine SQLite no instante do `INSERT`, permite reutilizar datas de reservas canceladas sem tabelas duplicadas e converte o conflito perdedor em retorno estruturado de tool com resposta HTTP `200`.
**Libraries:** aiosqlite

### aurora-assistant/TD-05

**Recommendation:** Impede até mesmo que a LLM registre `apartamento` alheio em `FunctionCall` e garante que nenhum `FunctionResponse` em `session.events` carregue códigos, visitantes ou apartamentos de terceiros.
**Libraries:** google-adk

### aurora-assistant/TD-06

**Recommendation:** Mantém o `root_agent` 100% livre do regulamento, dispensa chamadas externas de embeddings e assegura com precisão determinística que apenas o capítulo pertinente seja lido e registrado nos eventos da sessão.
**Libraries:** —

### aurora-assistant/TD-07

**Recommendation:** Padroniza todos os status HTTP exigidos (`201`, `200`, `404`, `409`, `422`), estrutura `eventos` de forma auditável e segura para as Garantias 2–4 e desacopla o identificador do modelo Gemini em variável de ambiente.
**Libraries:** fastapi, pydantic, google-genai

### aurora-assistant/TD-08

**Recommendation:** Empacota diretamente `src/` (`module-name = "src"`, `module-root = ""`) no `.venv` gerenciado pelo `uv`, mantendo os módulos direto na raiz de `src/` e oferecendo comandos curtos e à prova de erro para subir a API, restaurar o estado inicial e rodar a bateria das 5 garantias.
**Libraries:** pytest, httpx, ruff

## Inherited Decisions Detail

_No inherited TD details._

## Inherited Conventions

_None. Phase 01 is the first phase._

## Inherited Deferred Capabilities

_No inherited deferred capabilities._

## Non-UI / Deferred Capabilities

_None._

## Testing Requirements

_No testing guide available — layer requirements deferred to implementation._
