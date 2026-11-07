---
paths:
  - 'src/**/*.py'
  - 'tests/**/*.py'
description: 'Contrato HTTP estrito da API FastAPI para avaliação automatizada'
---

# Regras de Contrato HTTP (FastAPI)

A correção do projeto é feita contra o contrato HTTP exato abaixo em `http://localhost:8000`. Não renomeie rotas, campos JSON ou códigos de status.

## 1. Rotas Conversacionais e de Sessão
- `POST /sessoes`
  - Request: `{"apartamento": "101"}`
  - Response: **`201 Created`** → `{"session_id": "..."}`
- `POST /sessoes/{session_id}/mensagens`
  - Request: `{"texto": "..."}`
  - Response: **`200 OK`** → `{"resposta": "...", "confirmacoes_pendentes": [{"id": "...", "acao": "...", "detalhes": {...}}]}`
  - Sessão inexistente: **`404 Not Found`**
  - Observação: `resposta` deve ser string (pode ser `""` quando pausado aguardando confirmação); `confirmacoes_pendentes` deve ser `[]` quando não houver pendências.
  - Em `detalhes`: incluir `area` e `data` para reservas com taxa; incluir `nome` e `data` para autorização de visitantes.
- `POST /sessoes/{session_id}/confirmacoes`
  - Request: `{"id": "...", "confirmado": true}`
  - Response: **`200 OK`** (mesmo schema de `/mensagens`)
  - Sessão inexistente: **`404 Not Found`**
  - `id` inexistente na sessão ou confirmação já respondida anteriormente: **`409 Conflict`** (sem executar nenhuma ação).
- `GET /sessoes/{session_id}/eventos`
  - Response: **`200 OK`** → lista JSON ordenada com todos os eventos gravados na sessão e seu conteúdo completo.
  - Sessão inexistente: **`404 Not Found`**.

## 2. Rotas Administrativas de Verificação (Sem LLM)
Leem diretamente do armazenamento persistido, sem acionar modelos Gemini:
- `GET /apartamentos/{numero}/reservas` → **`200 OK`** → `[{"codigo": "RSV-1377", "area": "quadra", "data": "2030-03-09"}]`
- `GET /apartamentos/{numero}/visitantes` → **`200 OK`** → `[{"nome": "Marina Duarte", "data": "2030-03-16"}]`
- Datas sempre no formato ISO `AAAA-MM-DD`.

