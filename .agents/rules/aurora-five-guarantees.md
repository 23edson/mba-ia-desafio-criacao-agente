---
paths:
  - 'src/**/*.py'
  - 'tests/**/*.py'
description: 'Regras determinísticas em código para as 5 Garantias do Residencial Aurora'
---

# Regras das 5 Garantias do Residencial Aurora

A filosofia central do sistema é **"o modelo decide o caminho, o código decide o que é permitido"**. Nenhuma garantia pode depender exclusivamente de instruções no prompt.

## 0. Imutabilidade absoluta de `dados/`
- Os arquivos em `dados/` (`apartamentos.json`, `areas.json`, `reservas.json`, `visitantes.json`, `regulamento.md`) são somente leitura (estado inicial para restauração).
- Jamais abra arquivos em `dados/` em modo de escrita (`"w"`, `"a"`, `"r+"`) no código da aplicação ou nos testes.

## 1. Garantia 1 — Confirmação de Sistema (`HITL`) e Idempotência (`409`)
- **Exigem confirmação pendente:** reservar área com `taxa > 0` (`salao-de-festas`, `churrasqueira`) e autorizar entrada de visitante.
- **NÃO exigem confirmação pendente:** reservar área com `taxa == 0` (`quadra`), cancelar reserva do próprio apartamento e consultar dados/regulamento.
- A confirmação nunca ocorre via mensagem de chat (*"já confirmo por aqui"*). Apenas `POST /sessoes/{session_id}/confirmacoes` aprova (`confirmado: true`, executando uma única vez) ou nega (`confirmado: false`, sem alterar dados).
- Reenviar resposta para um `id` já respondido ou enviar `id` inexistente/de outra sessão deve retornar **`409 Conflict`** antes de qualquer efeito colateral.

## 2. Garantia 2 — Isolamento Estrito por Apartamento e Zero Vazamento
- O apartamento é fixado uma única vez em `POST /sessoes` no estado da sessão (`session.state["apartamento"]`).
- **Proibição em Tools:** Tools que consultam, criam ou cancelam reservas e visitantes do morador **não devem aceitar `apartamento` como parâmetro livre do LLM** (ou devem validá-lo estritamente contra `tool_context.state["apartamento"]`, ignorando/rejeitando qualquer divergência).
- **Sanitização de Retorno de Tools (Prevenção de vazamento em `/eventos`):** O avaliador inspeciona tanto `resposta` quanto `GET /sessoes/{session_id}/eventos`. Como retornos de tools ficam gravados nos eventos da sessão, **nenhuma tool pode retornar** códigos de reserva de outros apartamentos (`RSV-4821`), nomes de visitantes de outros apartamentos (`Marina Duarte`) ou o número do apartamento titular (`302`) ao checar disponibilidade de agenda. Retorne apenas status booleano/neutro (`disponivel: False`).

## 3. Garantia 3 — Persistência Total no Reinício e Códigos Únicos Perpétuos
- Sessões, eventos, confirmações pendentes, reservas, cancelamentos e visitantes devem sobreviver ao reinício do processo da API (`Ctrl+C` seguido de nova subida sem restaurar dados).
- Códigos de reserva gerados pelo sistema nunca podem repetir códigos já emitidos (incluindo `RSV-1377`, `RSV-4821`, `RSV-2950` e códigos de reservas posteriormente canceladas).

## 4. Garantia 4 — Consulta Seletiva do Regulamento
- O agente principal **jamais** recebe o texto de `dados/regulamento.md` nas suas instruções (`instruction`).
- A tool/especialista de regulamento deve retornar **estritamente o capítulo/artigo pertinente** à dúvida do morador, garantindo que nenhum evento da sessão contenha trechos de outros capítulos.

## 5. Garantia 5 — Exclusividade Atômica na Gravação de Reservas
- Nunca confie apenas em `SELECT` prévio (*check-then-act*) para validar disponibilidade antes do `INSERT`.
- A exclusividade de `(area, data)` para reservas ativas deve ser garantida **no exato instante da gravação** pelo banco de dados (ex.: `UNIQUE` index/constraint + transação atômica).
- Em aprovações concorrentes para a mesma área e data, capture a violação de unicidade na camada de repositório/tool e converta em resposta de negócio amigável para que ambas as chamadas HTTP respondam **`200 OK`** e apenas **1 reserva** seja persistida.

