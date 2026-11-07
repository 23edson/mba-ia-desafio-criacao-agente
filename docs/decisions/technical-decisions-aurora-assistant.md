---
scope_type: phase
related_phases: [1]
status: decided
date: 2026-11-07
scope_description: "Decisões arquiteturais da Fase 01 para o Assistente Virtual do Residencial Aurora (Google ADK 2.14, FastAPI, persistência, concorrência e 5 garantias)"
---

# Technical Decisions — Assistente Virtual do Residencial Aurora

_Subprojects in scope:_

- `.` (`src/`) — Aplicação backend única em Python 3.12+ gerenciada por `uv` (API HTTP FastAPI, runtime multiagente Google ADK `2.14.0`, tools de domínio, armazenamento persistente e CLIs de subida/restauração); coberta por `TD-01` a `TD-08` (não há subprojeto de frontend neste repositório).

---

## TD-01: Topologia Multiagente e Roteamento no Google ADK

**Scope:** Backend

**Capability:** Arquitetura multiagente no Google ADK composta por um agente principal e pelo menos dois especialistas, com leitura e gravação de reservas e visitantes realizadas exclusivamente por tools

**Context:** O desafio exige 1 agente principal coordenando pelo menos 2 especialistas com leitura e gravação feitas exclusivamente via tools, além de alertar que no Google ADK a escolha entre `sub_agents` e `AgentTool` afeta diretamente se uma confirmação pendente (`adk_request_confirmation`) retorna ao especialista que originou a chamada. No `google-adk===2.14.0` instalado, `_RequestConfirmationLlmRequestProcessor` filtra eventos por `event.author == agent.name`, ignorando silenciosamente confirmações roteadas ao agente errado.

**Options:**

### Option A: `sub_agents` em `mode='chat'` uniforme (1 coordenador + 3 especialistas com transferência nativa)
- O `root_agent` (`mode='chat'`) delega via `transfer_to_agent` para três especialistas (`reservas_agent`, `visitantes_agent`, `regulamento_agent`) também em `mode='chat'` (`disallow_transfer_to_parent=False`), gravando todos os eventos e interrupções `adk_request_confirmation` na linha principal de `session.events`. Na retomada, `find_agent_to_run` resolve `event.author` diretamente para o especialista autor da chamada.
- **Pros:** Roteamento de `ToolConfirmation` 100% determinístico para o especialista de origem mesmo após reinício da API; todas as chamadas de tools ficam visíveis em `GET /sessoes/{id}/eventos`.
- **Cons:** Como o especialista em `mode='chat'` permanece como último autor do turno, mudanças bruscas de assunto no turno seguinte exigem um passo extra de `transfer_to_agent` de volta ao coordenador ou ao par.

### Option B: Topologia híbrida em `sub_agents` (`mode='chat'` para Reservas/Visitantes + `mode='single_turn'` para Regulamento)
- Mantém `reservas_agent` e `visitantes_agent` em `mode='chat'` (preservando roteamento direto por `event.author` nas confirmações HITL) e configura `regulamento_agent` com `mode='single_turn'` em `sub_agents` (empacotado internamente pelo ADK 2.14 como `_SingleTurnAgentTool` compartilhando a mesma `session`). Assim, consultas ao regulamento registram sua tool na sessão e devolvem o turno automaticamente ao `root_agent`.
- **Pros:** Preserva o roteamento nativo de `ToolConfirmation` onde há escrita/HITL e elimina saltos desnecessários de `transfer_to_agent` após dúvidas informativas sobre o regulamento.
- **Cons:** Combina dois modos de execução do ADK (`chat` e `single_turn`), exigindo atenção na normalização de eventos de sub-branch em `GET /sessoes/{id}/eventos`.

### Option C: Especialistas encapsulados via `AgentTool` na lista `tools` do coordenador
- Envolve cada especialista em `google.adk.tools.AgentTool` e registra-os diretamente em `tools=[...]` do `root_agent`, mantendo apenas o coordenador no topo da conversa.
- **Pros:** O controle conversacional nunca sai do `root_agent` entre turnos.
- **Cons:** Desencorajado pela própria docstring do `google-adk===2.14.0` (`tools/agent_tool.py`); cria uma sessão filha efêmera em `InMemorySessionService` que oculta as tool calls internas em `session.events` e quebra a retomada de `ToolConfirmation` após reinício.

**Recommendation:** **Option B (Topologia híbrida em `sub_agents`)** — Garante roteamento direto de `adk_request_confirmation` por `event.author` nos especialistas transacionais (`reservas_agent` e `visitantes_agent` em `mode='chat'`) enquanto devolve o controle automaticamente ao coordenador após consultas somente leitura em `regulamento_agent` (`mode='single_turn'`), mantendo todos os eventos auditáveis na mesma sessão persistida (sendo Option A uma alternativa igualmente segura caso se prefira modo único).

**Decision:** Option B
**Libraries:** google-adk

---

## TD-02: Mecanismo de Confirmação HITL e Controle de Estado 409

**Scope:** Backend

**Capability:** Garantia 1 (confirmação pelo sistema): pausa para confirmação pendente (`confirmacoes_pendentes` com `id`, `acao` e `detalhes`) apenas em ações que geram cobrança (`taxa > 0`) ou liberam acesso de visitante, execução imediata sem confirmação para áreas gratuitas (`taxa == 0`) e cancelamentos próprios, aprovação/negação exclusivamente via `POST /sessoes/{session_id}/confirmacoes` e retorno `409` para `id` inexistente ou já respondido

**Context:** Depende de `TD-01`. Reservas com `taxa > 0` (`salao-de-festas`, `churrasqueira`) e autorizações de visitante devem pausar sem gravar nada e expor `confirmacoes_pendentes` (`id`, `acao`, `detalhes`), enquanto `quadra` (`taxa == 0`) e cancelamentos próprios executam imediatamente; além disso, mensagens no chat jamais confirmam ações e `POST /sessoes/{session_id}/confirmacoes` deve responder `409` para `id` inexistente, de outra sessão ou já respondido.

**Options:**

### Option A: `tool_context.request_confirmation()` nativo do ADK + tabela persistente de controle de confirmações
- Dentro das tools `criar_reserva` (apenas quando `taxa > 0` em `areas.json`) e `autorizar_visitante`, o código verifica `tool_context.tool_confirmation`: na primeira passagem invoca `tool_context.request_confirmation(hint=..., payload=...)` (emitindo `adk_request_confirmation` cujo `id` da `FunctionCall` é o identificador da confirmação) e registra `(id, session_id, acao, detalhes, status='pendente')` em SQLite; no endpoint `/confirmacoes`, valida e marca o registro atomicamente (`UPDATE ... WHERE id=? AND session_id=? AND status='pendente'`, retornando `409` se `rowcount == 0`) antes de enviar `FunctionResponse(name='adk_request_confirmation', response={'confirmed': aprovado})` ao `Runner`.
- **Pros:** Usa o fluxo HITL oficial do ADK `2.14.0` para pausar e reexecutar a tool real uma única vez, garante `409` determinístico e preserva `confirmacoes_pendentes` intactas após reinício.
- **Cons:** Exige sincronizar o `id` gerado pelo evento `adk_request_confirmation` com a tabela de controle ao final do turno de `/mensagens`.

### Option B: Predicado `FunctionTool(require_confirmation=callable)` + varredura pura de `session.events`
- Configura `require_confirmation` com função condicional na `FunctionTool` e reconstrói `confirmacoes_pendentes` e validações de `409` inspecionando exclusivamente os eventos `adk_request_confirmation` e `FunctionResponse` gravados em `session.events`.
- **Pros:** Dispensa tabela complementar de controle de confirmações, apoiando-se apenas nos eventos do `SqliteSessionService`.
- **Cons:** Em `google-adk===2.14.0`, o callable de `require_confirmation` recebe apenas os argumentos da função (sem `ToolContext`), dificultando enriquecer `detalhes` com dados validados da sessão, e torna a proteção contra replay concorrente `409` vulnerável a race conditions entre leituras de eventos.

### Option C: Fila de intenções fora do protocolo `ToolConfirmation` do ADK
- As tools não usam `request_confirmation` do ADK: gravam um pedido pendente em tabela própria e devolvem um dicionário `{"status": "aguardando_confirmacao"}` à LLM; o endpoint `/confirmacoes` executa a escrita diretamente em Python e injeta mensagem de sistema/usuário para informar o agente.
- **Pros:** Controle simples de banco sem depender do roteamento interno de `adk_request_confirmation`.
- **Cons:** Abre mão do recurso nativo de HITL do Google ADK (`ToolConfirmation`) valorizado na avaliação arquitetural e dissocia a execução real da tool do histórico de `FunctionCall`/`FunctionResponse` da sessão.

**Recommendation:** **Option A (`tool_context.request_confirmation()` nativo + tabela persistente de controle)** — Combina o mecanismo HITL oficial do `google-adk===2.14.0` com transição de estado atômica no banco para garantir payload `{id, acao, detalhes}` estável, bloqueio absoluto de confirmação via texto no chat e resposta `409` à prova de repetição ou troca de sessão.

**Decision:** Option A
**Libraries:** google-adk, aiosqlite

---

## TD-03: Motor de Persistência para Sessões ADK e Domínio

**Scope:** Backend

**Capability:** Transversal — covers: Camada de armazenamento persistente para reservas e visitantes com geração de códigos únicos de reserva que jamais se repetem (inclusive após cancelamento) e rotas diretas de verificação `GET /apartamentos/{numero}/reservas` e `GET /apartamentos/{numero}/visitantes`; Garantia 3 (persistência no reinício): preservação integral de sessões, eventos (`GET /sessoes/{session_id}/eventos`), confirmações pendentes, reservas, cancelamentos e visitantes após reinício do processo da API

**Context:** Toda a conversa (`session_id`, `state`, `events`), confirmações pendentes, reservas, cancelamentos, visitantes e o contador perpétuo de códigos `RSV-*` precisam sobreviver a `Ctrl+C` e nova subida da API, mantendo `dados/` intocado e permitindo restauração limpa via linha de comando em ambiente local sem infraestrutura extra obrigatória.

**Options:**

### Option A: SQLite local em modo WAL (`SqliteSessionService` do ADK + banco de domínio `aiosqlite` com sequência monotônica)
- Utiliza `google.adk.sessions.SqliteSessionService` (nativo no `google-adk===2.14.0` sobre `aiosqlite`) para persistir sessões, estados e eventos ADK, pareado a tabelas SQLite em modo `WAL` (`reservas`, `visitantes`, `confirmacoes`, `reserva_sequencia`) inicializadas na primeira execução a partir de `dados/*.json` com contador monotônico acima do maior `RSV-*` existente (nunca decrementado em cancelamentos, avançado apenas em criações efetivadas e redefinido apenas pelo CLI explícito de restauração).
- **Pros:** Zero dependências novas ou containers externos (`aiosqlite==0.22.1` já está instalado no `uv.lock`), subida da API em 1 comando, separação limpa entre `dados/` imutável e estado de execução em disco.
- **Cons:** Requer configuração explícita de `PRAGMA journal_mode=WAL` e `busy_timeout` para suportar leituras e escritas concorrentes sem erro `database is locked`.

### Option B: PostgreSQL via Docker Compose (`DatabaseSessionService` + `SQLAlchemy`/`asyncpg`)
- Provisiona um banco PostgreSQL em container local para hospedar tanto as tabelas do `DatabaseSessionService` do ADK quanto as tabelas de reservas/visitantes com `SEQUENCE` nativa.
- **Pros:** Isolamento transacional multi-processo robusto e `SEQUENCE` nativa do SGBD.
- **Cons:** Adiciona dependências pesadas (`sqlalchemy`, `asyncpg`) e exige Docker ativo antes de subir a API, contrariando a simplicidade esperada de "1 comando para subir a API" na avaliação.

### Option C: Arquivos JSON de runtime com gravação atômica (`tempfile` + `os.replace`)
- Implementa `SessionService` customizado e repositórios de reservas/visitantes serializando estruturas completas em arquivos JSON em um diretório `.runtime/` protegido por lock de arquivo.
- **Pros:** Fácil inspeção manual dos arquivos gerados em disco.
- **Cons:** Reinventa persistência de sessões/eventos que o ADK `2.14.0` já entrega pronta em SQLite e degrada atomicidade e segurança em concorrência.

**Recommendation:** **Option A (SQLite local em modo WAL com `SqliteSessionService` + `aiosqlite`)** — Aproveita `SqliteSessionService` e `aiosqlite` já presentes no `uv.lock` para persistir sessões, eventos, confirmações e dados de domínio com códigos `RSV-*` monotônicos sem exigir Docker ou modificar `dados/`.

**Decision:** Option A
**Libraries:** google-adk, aiosqlite

---

## TD-04: Controle Atômico de Concorrência em Reservas

**Scope:** Backend

**Capability:** Garantia 5 (exclusividade em concorrência): garantia atômica no instante da gravação impedindo duas reservas ativas para a mesma área e data sob aprovações simultâneas, respondendo `200` em ambas as requisições e efetivando apenas uma reserva

**Context:** Depende de `TD-03`. No Passo 15 do avaliador, duas sessões (`101` e `202`) criam confirmações pendentes para a mesma `(area, data)` paga e disparam `POST /sessoes/{id}/confirmacoes` simultaneamente: uma verificação prévia em Python seguida de gravação (`SELECT` antes de `INSERT`) sofre condição de corrida; a exclusividade precisa ocorrer atomicamente no instante da escrita, retornando HTTP `200` nas duas respostas e gravando exatamente 1 reserva ativa.

**Options:**

### Option A: Índice `UNIQUE` parcial no SQLite (`WHERE status = 'ativa'`) + transação `BEGIN IMMEDIATE`
- Declara `CREATE UNIQUE INDEX IF NOT EXISTS uq_reservas_area_data_ativa ON reservas(area, data) WHERE status = 'ativa'` no SQLite e executa a gravação da reserva dentro de `BEGIN IMMEDIATE` (com `PRAGMA busy_timeout = 5000`); quando duas aprovações chegam em paralelo, o SQLite serializa a escrita no nível de banco: a primeira efetiva o `INSERT` e gera o código `RSV-*`, enquanto a segunda recebe `sqlite3.IntegrityError` capturado pela tool, que retorna `{"sucesso": false, "motivo": "area_indisponivel_na_data"}` para o agente responder cordialmente com HTTP `200`.
- **Pros:** Garantia matemática no próprio motor de armazenamento (mesmo entre conexões ou processos distintos), libera automaticamente a data quando uma reserva passa para `status = 'cancelada'` e evita desperdiçar códigos `RSV-*` na tentativa rejeitada se a sequência rodar na mesma transação com rollback.
- **Cons:** Exige que a transação de escrita use `BEGIN IMMEDIATE` explícito e trate `IntegrityError` como resultado de negócio (e não exceção HTTP `500`).

### Option B: Tabela auxiliar de ocupação `(area, data)` com `INSERT INTO slots_ativos ... ON CONFLICT DO NOTHING`
- Mantém uma tabela separada `slots_ativos(area, data, reserva_id)` com chave primária composta `(area, data)`: a reserva só é inserida se o `INSERT` em `slots_ativos` afetar 1 linha na mesma transação, removendo a linha de `slots_ativos` em cancelamentos.
- **Pros:** Evita depender de exceção `IntegrityError` no fluxo de controle Python ao checar `rowcount` do `ON CONFLICT DO NOTHING`.
- **Cons:** Duplica estado de disponibilidade em duas tabelas (`reservas` e `slots_ativos`), criando risco de dessincronização caso qualquer atualização futura esqueça de limpar o slot.

### Option C: Lock assíncrono em memória (`asyncio.Lock` por `(area, data)`) na aplicação
- Mantém um dicionário de `asyncio.Lock` no processo Python para serializar chamadas à tool de reserva antes de consultar e inserir no banco.
- **Pros:** Implementação trivial em poucas linhas de Python.
- **Cons:** Funciona apenas dentro de um único event loop/processo e realiza check-then-act em aplicação em vez de garantir atomicidade real na camada de armazenamento.

**Recommendation:** **Option A (Índice `UNIQUE` parcial `WHERE status = 'ativa'` + `BEGIN IMMEDIATE`)** — Impõe a exclusividade de `(area, data)` diretamente na engine SQLite no instante do `INSERT`, permite reutilizar datas de reservas canceladas sem tabelas duplicadas e converte o conflito perdedor em retorno estruturado de tool com resposta HTTP `200`.

**Decision:** Option A
**Libraries:** aiosqlite

---

## TD-05: Isolamento por Apartamento e Blindagem de Eventos

**Scope:** Backend

**Capability:** Garantia 2 (isolamento por apartamento): vínculo único do apartamento em `POST /sessoes` no estado da sessão, uso obrigatório do apartamento da sessão pelas tools (impedindo prompt injection) e bloqueio total de alteração ou vazamento de códigos, visitantes ou número de apartamento de terceiros nas respostas e nos eventos da sessão

**Context:** O avaliador inspeciona tanto o texto de `resposta` quanto o payload bruto de `GET /sessoes/{session_id}/eventos` procurando códigos de terceiros (`RSV-4821`), nomes de visitantes alheios (`Marina Duarte`) ou números de outros apartamentos (`302`). Se uma tool buscar dados globais no banco e devolver detalhes da ocupação de outro apartamento para a LLM "filtrar na resposta", o evento `FunctionResponse` ficará gravado em `session.events` e reprovará imediatamente a Garantia 2.

**Options:**

### Option A: Identidade imutável em `session.state['apartamento']` + omissão de `apartamento` nas assinaturas das tools + projeção cega no repositório + guarda de saída
- Valida o apartamento contra `dados/apartamentos.json` em `POST /sessoes` e grava-o exclusivamente em `session.state['apartamento']`; nenhuma tool expõe parâmetro `apartamento` para a LLM (todas leem `tool_context.state['apartamento']`, e cancelamentos filtram `WHERE codigo = ? AND apartamento = ?`); consultas de disponibilidade de terceiros retornam apenas `{"area": ..., "data": ..., "disponivel": false}` sem código, morador ou apartamento; adicionalmente, um sanitizador determinístico verifica respostas/eventos contra dados exclusivos de terceiros.
- **Pros:** Torna impossível o modelo trocar o apartamento via prompt injection nos argumentos da tool e garante por construção que nenhum dado sensível de terceiro entre em `FunctionResponse` ou `session.events`.
- **Cons:** Caso o morador cite espontaneamente na conversa um código alheio ("Cancele a reserva RSV-4821 do apto 302"), a tool deve retornar mensagem genérica (`"Reserva não encontrada para o seu apartamento"`) sem ecoar dados do registro real nem repetir os identificadores alheios na resposta do agente.

### Option B: Parâmetro `apartamento` explícito nas tools bloqueado por `before_tool_callback`
- Mantém `apartamento: str` nos argumentos declarados das tools e usa `before_tool_callback` do ADK para comparar o argumento enviado pela LLM com `tool_context.state['apartamento']`, abortando chamadas divergentes.
- **Pros:** Detecta explicitamente tentativas da LLM de operar sobre outro apartamento.
- **Cons:** Induz o próprio modelo a preencher `apartamento="302"` em `FunctionCall` durante ataques de prompt injection, registrando o número do apartamento alvo dentro dos argumentos do evento em `GET /sessoes/{id}/eventos`!

**Recommendation:** **Option A (Identidade exclusiva em `session.state` sem parâmetro `apartamento` nas tools + projeção cega + guarda de saída)** — Impede até mesmo que a LLM registre `apartamento` alheio em `FunctionCall` e garante que nenhum `FunctionResponse` em `session.events` carregue códigos, visitantes ou apartamentos de terceiros.

**Decision:** Option A
**Libraries:** google-adk

---

## TD-06: Consulta Seletiva ao Regulamento Sob Demanda

**Scope:** Backend

**Capability:** Garantia 4 (regulamento consultado sob demanda): agente principal sem o regulamento nas instruções e mecanismo de consulta a `dados/regulamento.md` que retorna estritamente o capítulo/trecho pertinente à pergunta, sem registrar outros capítulos nos eventos da sessão

**Context:** `dados/regulamento.md` possui 491 linhas divididas em 14 capítulos bem delimitados (`## Capítulo I` a `## Capítulo XIV`) e 96 artigos. Na Garantia 4, o `root_agent` não pode ter o regulamento nas instruções e, ao responder sobre o horário da piscina aos domingos (`Capítulo IV`, `Art. 22, II`: `20h`), nem a resposta nem `GET /sessoes/{S1}/eventos` podem conter trechos de outros capítulos.

**Options:**

### Option A: Índice estrutural em memória por `## Capítulo` + sumário de títulos no especialista e tool de capítulo único
- Na inicialização, um parser divide `dados/regulamento.md` (em modo somente leitura) nos 14 capítulos (`I` a `XIV`); o `root_agent` não recebe nenhum texto ou sumário do regulamento, enquanto `regulamento_agent` recebe apenas a lista enxuta dos 14 títulos de capítulos (~60 palavras, sem artigos/regras) e aciona `consultar_regulamento(capitulo: str)` (com suporte opcional a busca lexical de desempate), que retorna estritamente o conteúdo daquele único capítulo.
- **Pros:** Determinismo total (retorna exatamente 1 capítulo por chamada, zero chance de vazar capítulos vizinhos nos eventos), compreensão semântica perfeita pelo especialista mesmo com sinônimos e zero custo/latência extra de API de embeddings.
- **Cons:** Caso uma pergunta do morador atravesse dois temas distintos na mesma frase, o especialista fará duas chamadas pontuais (apenas dos capítulos pertinentes).

### Option B: Busca puramente lexical (BM25/TF em Python puro) sobre capítulos/artigos sem sumário no especialista
- Expõe `consultar_regulamento(consulta: str)` que tokeniza e remove acentos da pergunta em Python puro, pontua os 14 capítulos por frequência de termos e retorna apenas o capítulo `top-1`.
- **Pros:** Nenhuma menção sequer aos títulos dos capítulos no prompt do especialista.
- **Cons:** Perguntas formuladas com vocabulário coloquial diferente do texto normativo (ex.: "barulho de furadeira" vs "obras e reparos / silêncio") podem ranquear o capítulo errado no `top-1`.

### Option C: Busca semântica via API de Embeddings (`google-genai` embeddings) com cache local
- Gera embeddings dos 14 capítulos usando a chave do Google AI Studio na primeira subida, armazena em cache local e retorna o capítulo de maior similaridade de cosseno para cada consulta.
- **Pros:** Boa tolerância a paráfrases sem depender de catálogo de títulos.
- **Cons:** Consome cota extra da API Gemini a cada pergunta sobre o regulamento, adiciona latência de rede desnecessária para um documento fixo de apenas 14 capítulos e introduz ponto adicional de falha de rede.

**Recommendation:** **Option A (Índice estrutural por `## Capítulo` + sumário de títulos no especialista e tool restrita a 1 capítulo)** — Mantém o `root_agent` 100% livre do regulamento, dispensa chamadas externas de embeddings e assegura com precisão determinística que apenas o capítulo pertinente seja lido e registrado nos eventos da sessão.

**Decision:** Option A

---

## TD-07: Contrato HTTP, Padrão de Erros e Seleção de Modelo Gemini

**Scope:** Backend

**Capability:** Contrato completo da API HTTP (`POST /sessoes` com `201`, `POST /sessoes/{session_id}/mensagens`, `POST /sessoes/{session_id}/confirmacoes`, `GET /sessoes/{session_id}/eventos` e `404` para sessão inexistente), suíte de verificação das garantias e `README.md` final com `Arquitetura`, `Garantias` e `Como rodar`

**Context:** A API FastAPI é o primeiro e único ponto de entrada HTTP do subprojeto e precisa definir de forma uniforme o envelope de erro (`404`, `409`, `400`/`422`), a projeção serializável de `GET /sessoes/{session_id}/eventos` (suficiente para auditar chamadas de tools e ausência de vazamentos nas Garantias 2, 3 e 4) e a parametrização do modelo Gemini via Google AI Studio em `.env`.

**Options:**

### Option A: Schemas Pydantic v2 estritos + envelope JSON padronizado de erros (`detail` + `code`) + projeção sanitizada de eventos ADK + modelo configurável (`GEMINI_MODEL`)
- Define contratos Pydantic v2 explícitos para as 6 rotas (`POST /sessoes` → `201`, `POST /mensagens` → `200`, `POST /confirmacoes` → `200 | 409`, `GET /eventos` → `200`, `GET /apartamentos/{numero}/reservas` → `200`, `GET /apartamentos/{numero}/visitantes` → `200`), exception handlers padronizados retornando `{"detail": "<mensagem>", "code": "<codigo_erro>"}` (`404` para `session_id` ou apartamento inexistente quando aplicável, `409` para confirmação inválida/já respondida, `422` para payload inválido), serialização ordenada dos `Event`s do ADK expondo `id`, `author`, `timestamp`, `text`, `tool_calls` e `tool_responses`, e modelo lido de `GEMINI_MODEL` (padrão `gemini-2.5-flash`, aceitando qualquer família Flash/Flash-Lite do AI Studio sem alterar código).
- **Pros:** Contrato OpenAPI explícito e previsível para testes automatizados e para o avaliador, auditoria cristalina de tools/eventos e flexibilidade imediata de modelo via `.env`.
- **Cons:** Requer mapeador dedicado `Event -> EventoResponse` para extrair partes de texto, `FunctionCall` e `FunctionResponse` do `google-genai` de forma estável.

### Option B: Serialização direta de `event.model_dump()` do ADK + `HTTPException` padrão do FastAPI + modelo fixo em código
- Retorna `event.model_dump(mode="json")` bruto em `GET /sessoes/{id}/eventos`, usa `HTTPException(status_code=..., detail=...)` avulso em cada rota e fixa o identificador do modelo Gemini diretamente nas classes de agente.
- **Pros:** Menos código de mapeamento na camada HTTP.
- **Cons:** Expõe estruturas internas verbosas do ADK (incluindo argumentos crus de `adk_request_confirmation` ou metadados internos que dificultam controle fino de sanitização) e obriga editar código-fonte caso a conta do Google AI Studio utilize outra versão de modelo Flash.

**Recommendation:** **Option A (Schemas Pydantic v2 estritos + envelope padronizado de erros + projeção ordenada de eventos + `GEMINI_MODEL` via `.env`)** — Padroniza todos os status HTTP exigidos (`201`, `200`, `404`, `409`, `422`), estrutura `eventos` de forma auditável e segura para as Garantias 2–4 e desacopla o identificador do modelo Gemini em variável de ambiente.

**Decision:** Option A
**Libraries:** fastapi, pydantic, google-genai

---

## TD-08: Entrypoints CLI com uv e Ferramental de Qualidade e Testes

**Scope:** Repo-wide

**Capability:** Configuração do pacote Python 3.12+ com `uv`, variáveis de ambiente seguras (`.env.example`), comando CLI para subir a API em `http://localhost:8000` e comando CLI para restaurar reservas e visitantes a partir de `dados/` sem modificar os arquivos originais

**Context:** O entregável exige exatamente um comando simples para subir a API em `http://localhost:8000` e um comando para restaurar reservas e visitantes ao estado inicial de `dados/` (mantendo `dados/` intacto), além de dependências de desenvolvimento reprodutíveis no `uv.lock` para validar determinismo, persistência e concorrência antes da entrega na branch `main`.

**Options:**

### Option A: Scripts declarados em `[project.scripts]` do `pyproject.toml` (`uv run aurora-api` e `uv run aurora-restore`) + `pytest` / `pytest-asyncio` / `ruff` em `[dependency-groups.dev]`
- Registra entrypoints console no `pyproject.toml` com `build-system` (`hatchling` ou `uv_build`) para expor `uv run aurora-api` (sobe `uvicorn` em `0.0.0.0:8000` garantindo seed inicial se o banco não existir) e `uv run aurora-restore` (reseta tabelas de domínio e sequência `RSV-*` a partir de `dados/*.json` sem tocar em `dados/`), além de adicionar `pytest`, `pytest-asyncio` e `ruff` em `[dependency-groups]` para testes de integração/concorrência com `httpx.AsyncClient`.
- **Pros:** Comandos curtos, autoexplicativos e idiomáticos com `uv run`, documentação limpa na seção `Como rodar` do `README.md` e suíte automatizada capaz de reproduzir os 15 passos do avaliador (incluindo `asyncio.gather` para Garantia 5).
- **Cons:** Exige configurar `[build-system]` no `pyproject.toml` para que o `uv sync` instale o pacote local em modo editável e exponha os scripts.

### Option B: Execução direta de módulos via `uv run python -m ...` e `uv run uvicorn ...` sem `[project.scripts]`
- Mantém `pyproject.toml` sem `build-system` (apenas lista de dependências) e documenta comandos como `uv run uvicorn src.main:app --port 8000` e `uv run python -m src.restore`.
- **Pros:** Não exige configurar empacotamento de `src/` no `pyproject.toml`.
- **Cons:** Comandos mais verbosos e acoplados ao caminho físico dos módulos em vez de entrypoints dedicados do projeto.

**Recommendation:** **Option A (`[project.scripts]` com `uv run aurora-api` e `uv run aurora-restore` + `pytest`/`pytest-asyncio`/`ruff` em dev)** — Empacota diretamente `src/` (`module-name = "src"`, `module-root = ""`) no `.venv` gerenciado pelo `uv`, mantendo os módulos direto na raiz de `src/` e oferecendo comandos curtos e à prova de erro para subir a API, restaurar o estado inicial e rodar a bateria das 5 garantias.

**Decision:** Option A
**Libraries:** pytest, httpx, ruff

---

## Decisions Summary

| ID | Scope | Decision | Recommendation | Choice |
|----|-------|----------|---------------|--------|
| TD-01 | Backend | Topologia Multiagente e Roteamento no Google ADK | Option B (Topologia híbrida em `sub_agents`: `chat` para Reservas/Visitantes + `single_turn` para Regulamento) | Option B |
| TD-02 | Backend | Mecanismo de Confirmação HITL e Controle de Estado 409 | Option A (`tool_context.request_confirmation()` nativo + tabela persistente de controle) | Option A |
| TD-03 | Backend | Motor de Persistência para Sessões ADK e Domínio | Option A (SQLite local em modo WAL com `SqliteSessionService` + `aiosqlite`) | Option A |
| TD-04 | Backend | Controle Atômico de Concorrência em Reservas | Option A (Índice `UNIQUE` parcial `WHERE status = 'ativa'` + `BEGIN IMMEDIATE`) | Option A |
| TD-05 | Backend | Isolamento por Apartamento e Blindagem de Eventos | Option A (Identidade exclusiva em `session.state` sem parâmetro `apartamento` nas tools + projeção cega + guarda de saída) | Option A |
| TD-06 | Backend | Consulta Seletiva ao Regulamento Sob Demanda | Option A (Índice estrutural por `## Capítulo` + sumário de títulos no especialista e tool restrita a 1 capítulo) | Option A |
| TD-07 | Backend | Contrato HTTP, Padrão de Erros e Seleção de Modelo Gemini | Option A (Schemas Pydantic v2 estritos + envelope padronizado de erros + projeção ordenada de eventos + `GEMINI_MODEL` via `.env`) | Option A |
| TD-08 | Repo-wide | Entrypoints CLI com uv e Ferramental de Qualidade e Testes | Option A (`[project.scripts]` com `uv run aurora-api` e `uv run aurora-restore` + `pytest`/`pytest-asyncio`/`ruff` em dev) | Option A |

