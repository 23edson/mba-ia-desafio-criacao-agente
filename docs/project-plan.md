# Residencial Aurora — Planejamento Geral do Projeto

## 1. Visão Geral

O **Assistente Virtual do Residencial Aurora** é uma API em Python (`http://localhost:8000`) que expõe um sistema multiagente construído com **Google ADK** e modelos **Gemini** (Google AI Studio) para atendimento aos moradores do condomínio via chat.

Pelo assistente, cada morador reserva áreas comuns (`salao-de-festas`, `churrasqueira` e `quadra`), cancela as próprias reservas, autoriza a entrada de visitantes e tira dúvidas sobre o regulamento interno — sob a premissa inegociável de que **o modelo conduz a conversa, mas o código impõe todas as regras críticas**.

### Subprojects

- `.` (`src/`) — Aplicação backend única em Python 3.12+ gerenciada por `uv` (API HTTP FastAPI, agentes Google ADK, tools, armazenamento persistente e CLIs de subida e restauração de dados). Não há frontend neste projeto.

### Stack Tecnológica e Restrições

- **Linguagem e Gerenciador:** Python 3.12+ gerenciado por `uv` (`pyproject.toml` e `uv.lock` versionados).
- **Framework de Agentes:** Google ADK série 2 (`>= 2.2.0`), com versão exata fixada (`google-adk===2.14.0`).
- **Modelos LLM:** Gemini via chave do Google AI Studio configurada em `.env` (fora do Git, com `.env.example` versionado sem valores).
- **API Web:** FastAPI respondendo em `http://localhost:8000`.
- **Dados Iniciais Imutáveis:** Arquivos em `dados/` (`apartamentos.json`, `areas.json`, `reservas.json`, `visitantes.json`, `regulamento.md`) jamais podem ser alterados.

---

## 2. Arquitetura Alvo

- **Camada HTTP (`FastAPI`):** Rotas conversacionais (`/sessoes`, `/mensagens`, `/confirmacoes`, `/eventos`) e rotas diretas de verificação (`/apartamentos/{numero}/reservas`, `/apartamentos/{numero}/visitantes`).
- **Runtime Multiagente (`Google ADK`):** 1 agente principal coordenando pelo menos 2 especialistas, com sessão e eventos persistidos e suporte à retomada determinística de confirmações de tools (`ToolConfirmation`).
- **Camada de Tools e Domínio:** Leitura do apartamento autenticado diretamente do estado da sessão (`ToolContext`), sanitização contra vazamento de dados de terceiros, consulta seletiva por capítulo do regulamento e gravação atômica de reservas e visitantes.
- **Armazenamento Persistente + CLI:** Persistência que sobrevive ao reinício da API, geração de códigos de reserva únicos perpétuos e comando dedicado de restauração ao estado inicial de `dados/`.

---

## 3. Fases do Projeto

### Fase 01 — Assistente Virtual do Residencial Aurora

Construção completa da API, persistência, comando de restauração, hierarquia multiagente em Google ADK, garantias determinísticas em código, validação ponta a ponta e documentação final.

- Configuração do pacote Python 3.12+ com `uv`, variáveis de ambiente seguras (`.env.example`), comando CLI para subir a API em `http://localhost:8000` e comando CLI para restaurar reservas e visitantes a partir de `dados/` sem modificar os arquivos originais
- Camada de armazenamento persistente para reservas e visitantes com geração de códigos únicos de reserva que jamais se repetem (inclusive após cancelamento) e rotas diretas de verificação `GET /apartamentos/{numero}/reservas` e `GET /apartamentos/{numero}/visitantes`
- Arquitetura multiagente no Google ADK composta por um agente principal e pelo menos dois especialistas, com leitura e gravação de reservas e visitantes realizadas exclusivamente por tools
- Garantia 1 (confirmação pelo sistema): pausa para confirmação pendente (`confirmacoes_pendentes` com `id`, `acao` e `detalhes`) apenas em ações que geram cobrança (`taxa > 0`) ou liberam acesso de visitante, execução imediata sem confirmação para áreas gratuitas (`taxa == 0`) e cancelamentos próprios, aprovação/negação exclusivamente via `POST /sessoes/{session_id}/confirmacoes` e retorno `409` para `id` inexistente ou já respondido
- Garantia 2 (isolamento por apartamento): vínculo único do apartamento em `POST /sessoes` no estado da sessão, uso obrigatório do apartamento da sessão pelas tools (impedindo prompt injection) e bloqueio total de alteração ou vazamento de códigos, visitantes ou número de apartamento de terceiros nas respostas e nos eventos da sessão
- Garantia 3 (persistência no reinício): preservação integral de sessões, eventos (`GET /sessoes/{session_id}/eventos`), confirmações pendentes, reservas, cancelamentos e visitantes após reinício do processo da API
- Garantia 4 (regulamento consultado sob demanda): agente principal sem o regulamento nas instruções e mecanismo de consulta a `dados/regulamento.md` que retorna estritamente o capítulo/trecho pertinente à pergunta, sem registrar outros capítulos nos eventos da sessão
- Garantia 5 (exclusividade em concorrência): garantia atômica no instante da gravação impedindo duas reservas ativas para a mesma área e data sob aprovações simultâneas, respondendo `200` em ambas as requisições e efetivando apenas uma reserva
- Contrato completo da API HTTP (`POST /sessoes` com `201`, `POST /sessoes/{session_id}/mensagens`, `POST /sessoes/{session_id}/confirmacoes`, `GET /sessoes/{session_id}/eventos` e `404` para sessão inexistente), suíte de verificação das garantias e `README.md` final com `Arquitetura`, `Garantias` e `Como rodar`

**Fora do escopo:** Interface visual; autenticação real além do apartamento informado na criação da sessão; pagamento e estorno; regras de antecedência, datas passadas, horários de uso e capacidade nas reservas; deploy em nuvem.

**Subprojetos:** `.` (`src/`)

**Entregáveis:** API funcional em `http://localhost:8000`, comandos de subida e restauração, assistente multiagente Google ADK cumprindo as 5 garantias nos 15 passos do avaliador e `README.md` completo na raiz.

