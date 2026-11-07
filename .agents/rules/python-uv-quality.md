---
paths:
  - 'src/**/*.py'
  - 'tests/**/*.py'
  - 'pyproject.toml'
description: 'Padrões de qualidade Python 3.12+, gerenciamento uv e tratamento de erros'
---

# Qualidade de Código Python 3.12+ e `uv`

## 1. Ambiente e Dependências
- Compatibilidade obrigatória com **Python >= 3.12** (`requires-python = ">=3.12"`).
- Gerenciar dependências, ambientes e execução exclusivamente via `uv` (`uv add`, `uv sync`, `uv run`), mantendo `pyproject.toml` e `uv.lock` sincronizados.
- Manter a versão de `google-adk` **exatamente fixada** na série 2 (`>= 2.2.0`).

## 2. Tratamento de Erros e Camadas
- **Nunca engolir exceções silenciosamente:** blocos `try/except` nunca devem ignorar falhas inesperadas sem relançar ou traduzir explicitamente para um resultado de domínio previsto.
- **Separação de responsabilidades:** repositórios levantam exceções/resultados de domínio claros (ex.: conflito de reserva na mesma área/data, reserva não encontrada para o apartamento da sessão), tools traduzem resultados de domínio para respostas estruturadas ao agente, e rotas FastAPI traduzem erros de sessão/confirmação para `404` / `409`.

## 3. Segurança e Higiene de Repositório
- Nunca incluir chaves de API hardcoded ou versionar `.env`.
- Manter `.env.example` atualizado com todas as variáveis lidas pela configuração da aplicação.

