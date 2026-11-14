"""Modelos Pydantic v2 estritos dos contratos HTTP da API do Residencial Aurora."""

from __future__ import annotations

from typing import Any

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StrictBool,
    field_validator,
    model_validator,
)


class CriarSessaoRequest(BaseModel):
    """Corpo de `POST /sessoes`."""

    model_config = ConfigDict(extra="forbid")

    apartamento: str = Field(..., min_length=1)

    @field_validator("apartamento")
    @classmethod
    def _validate_apartamento_not_blank(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("O número do apartamento não pode ser vazio.")
        return stripped


class CriarSessaoResponse(BaseModel):
    """Resposta `201` de `POST /sessoes`."""

    model_config = ConfigDict(extra="forbid")

    session_id: str
    apartamento: str


class MensagemRequest(BaseModel):
    """Corpo de `POST /sessoes/{session_id}/mensagens` (aceita `texto` ou `mensagem`)."""

    model_config = ConfigDict(extra="forbid")

    mensagem: str = Field(..., min_length=1)

    @model_validator(mode="before")
    @classmethod
    def _normalize_texto_or_mensagem(cls, data: Any) -> Any:
        if isinstance(data, dict) and "texto" in data and "mensagem" not in data:
            normalized = dict(data)
            normalized["mensagem"] = normalized.pop("texto")
            return normalized
        return data

    @field_validator("mensagem")
    @classmethod
    def _validate_mensagem_not_blank(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("A mensagem não pode ser vazia.")
        return stripped


class ConfirmacaoRequest(BaseModel):
    """Corpo de `POST /sessoes/{session_id}/confirmacoes` com booleano estrito."""

    model_config = ConfigDict(extra="forbid")

    id: str = Field(..., min_length=1)
    aprovado: StrictBool

    @model_validator(mode="before")
    @classmethod
    def _normalize_confirmado_or_aprovado(cls, data: Any) -> Any:
        if isinstance(data, dict) and "confirmado" in data and "aprovado" not in data:
            normalized = dict(data)
            normalized["aprovado"] = normalized.pop("confirmado")
            return normalized
        return data

    @field_validator("id")
    @classmethod
    def _validate_id_not_blank(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("O identificador da confirmação não pode ser vazio.")
        return stripped


class ConfirmacaoPendenteSchema(BaseModel):
    """Item pendente de confirmação retornado em `confirmacoes_pendentes`."""

    model_config = ConfigDict(extra="forbid")

    id: str
    acao: str
    detalhes: dict[str, Any]


class InteracaoResponse(BaseModel):
    """Resposta `200` de `/mensagens` e `/confirmacoes`."""

    model_config = ConfigDict(extra="forbid")

    resposta: str
    confirmacoes_pendentes: list[ConfirmacaoPendenteSchema]


class ToolCallItemSchema(BaseModel):
    """Chamada de ferramenta registrada em um evento da sessão."""

    model_config = ConfigDict(extra="forbid")

    id: str
    name: str
    args: dict[str, Any]


class ToolResponseItemSchema(BaseModel):
    """Resposta de ferramenta registrada em um evento da sessão."""

    model_config = ConfigDict(extra="forbid")

    id: str
    name: str
    response: dict[str, Any]


class EventItemSchema(BaseModel):
    """Evento individual retornado por `GET /sessoes/{session_id}/eventos`."""

    model_config = ConfigDict(extra="forbid")

    id: str
    author: str
    timestamp: float | str
    text: str | None = None
    tool_calls: list[ToolCallItemSchema]
    tool_responses: list[ToolResponseItemSchema]


class ReservaItemSchema(BaseModel):
    """Item de reserva retornado por `GET /apartamentos/{numero}/reservas`."""

    model_config = ConfigDict(extra="forbid")

    codigo: str
    apartamento: str
    area: str
    data: str
    status: str


class VisitanteItemSchema(BaseModel):
    """Item de visitante retornado por `GET /apartamentos/{numero}/visitantes`."""

    model_config = ConfigDict(extra="forbid")

    apartamento: str
    nome: str
    data: str


class ErrorResponse(BaseModel):
    """Envelope padronizado de erro HTTP."""

    model_config = ConfigDict(extra="forbid")

    detail: str
    code: str
