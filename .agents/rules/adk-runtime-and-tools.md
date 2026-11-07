---
paths:
  - 'src/**/*.py'
description: 'Boas práticas de Google ADK v2 (Runner, App, SessionService, FunctionTool e ToolConfirmation)'
---

# Regras de Google ADK Runtime, Agentes e Tools

## 1. Versão e Consulta de Documentação
- O projeto utiliza **Google ADK série 2 (`google-adk===2.14.0`)**.
- Antes de usar classes como `LlmAgent`, `App`, `Runner`, `ResumabilityConfig`, `FunctionTool`, `AgentTool`, `ToolContext`, `ToolConfirmation`, `SqliteSessionService` ou `DatabaseSessionService`, consulte a documentação via MCP `context7` e/ou inspecione as assinaturas reais em `.venv/lib/python*/site-packages/google/adk/`.

## 2. Topologia Multiagente
- Deve existir **1 agente principal** e **pelo menos 2 especialistas**.
- Reservas e visitantes são sempre lidos e gravados por **tools**, nunca inferidos do histórico de conversa pelo modelo.
- As instruções (`instruction`) do agente principal devem ser enxutas, focadas em roteamento/coordenação e **sem** conteúdo de `dados/regulamento.md`.

## 3. Retomada Segura de Confirmações (`ToolConfirmation`)
- **Armadilha crítica:** No ADK, retomar uma confirmação pendente só executa a tool se o `Runner` entregar o `FunctionResponse` de confirmação ao **mesmo agente** que emitiu a solicitação `adk_request_confirmation`, inclusive quando a sessão é recarregada do armazenamento persistente após reiniciar o servidor.
- Sempre valide o fluxo completo (`POST /mensagens` → pausa → reinício do Runner/API → `POST /confirmacoes` com `confirmado: true` e `confirmado: false`) usando o serviço de sessão persistido real (nunca apenas `InMemorySessionService`).

## 4. Design de FunctionTools
- Use type hints claros e docstrings concisas em todas as funções expostas como tools para que o Gemini gere chamadas precisas.
- Receba `tool_context: ToolContext` nas tools que dependem de estado da sessão (`apartamento`) ou de confirmação condicional (`tool_context.request_confirmation(...)` / `require_confirmation`).
- Retorne dicionários JSON-serializáveis enxutos, contendo apenas os campos necessários para a resposta ao morador.

