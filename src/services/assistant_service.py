"""Orquestração de sessões ADK, mensagens, confirmações HITL e histórico de eventos."""

from __future__ import annotations

import os
from collections.abc import AsyncIterator, Collection
from contextlib import aclosing, asynccontextmanager
from pathlib import Path
from typing import Any

import aiosqlite
from google.adk.events.event import Event
from google.adk.flows.llm_flows.functions import REQUEST_CONFIRMATION_FUNCTION_CALL_NAME
from google.adk.models.base_llm import BaseLlm
from google.adk.runners import Runner
from google.adk.sessions.session import Session
from google.adk.sessions.sqlite_session_service import SqliteSessionService
from google.genai import types

from src.agents.root_agent import build_root_agent
from src.catalog import Catalog
from src.config import load_settings
from src.regulation.indexer import RegulationIndexer
from src.security.guardrails import (
    build_guardrail_policy,
    sanitize_structure,
    sanitize_text,
)
from src.storage.repositories import (
    ConfirmacoesRepository,
    ReservasRepository,
    VisitantesRepository,
)
from src.storage.seed import seed_if_empty

APP_NAME = "residencial_aurora"
DEFAULT_USER_ID = "morador"


class ApartmentNotFoundError(Exception):
    """Erro de domínio quando o apartamento não existe em `dados/apartamentos.json`."""

    code = "APARTMENT_NOT_FOUND"

    def __init__(self, apartamento: str) -> None:
        self.apartamento = apartamento
        super().__init__(f"Apartamento '{apartamento}' não encontrado no Residencial Aurora.")


class SessionNotFoundDomainError(Exception):
    """Erro de domínio quando `session_id` não existe no `SqliteSessionService`."""

    code = "SESSION_NOT_FOUND"

    def __init__(self, session_id: str) -> None:
        self.session_id = session_id
        super().__init__(f"Sessão '{session_id}' não encontrada.")


class ConfirmationConflictError(Exception):
    """Erro de domínio para confirmação inexistente, de outra sessão ou já respondida."""

    code = "CONFIRMATION_CONFLICT"

    def __init__(self, confirmation_id: str) -> None:
        self.confirmation_id = confirmation_id
        super().__init__(
            f"Confirmação '{confirmation_id}' inexistente, inválida para esta sessão "
            "ou já respondida anteriormente."
        )


class AuroraSqliteSessionService(SqliteSessionService):
    """`SqliteSessionService` configurado com `WAL` e `busy_timeout = 5000`."""

    @asynccontextmanager
    async def _get_db_connection(self) -> AsyncIterator[aiosqlite.Connection]:
        async with super()._get_db_connection() as db:
            await db.execute("PRAGMA journal_mode = WAL")
            await db.execute("PRAGMA busy_timeout = 5000")
            yield db


def _extract_event_text(event: Event) -> str:
    """Extrai o texto visível (não `thought`) de um `Event` do ADK."""
    if not event.content or not event.content.parts:
        return ""
    chunks: list[str] = []
    for part in event.content.parts:
        if part.text and not getattr(part, "thought", False):
            chunks.append(part.text)
    return "\n".join(chunk for chunk in chunks if chunk).strip()


def _safe_event_id(raw_id: str, forbidden_apts: Collection[str]) -> str:
    """Remove colisões acidentais de dígitos de outros apartamentos em UUIDs de eventos."""
    cleaned = raw_id
    for apt in sorted(forbidden_apts):
        while apt and apt in cleaned:
            cleaned = cleaned.replace(apt, f"{apt[0]}x{apt[-1]}")
    return cleaned


def _safe_timestamp(
    ts: float,
    prev_ts: float,
    forbidden_apts: Collection[str],
) -> float:
    """Normaliza o timestamp para 1 casa decimal monotônica sem colisão com outros aptos."""
    candidate = max(round(float(ts), 1), prev_ts)
    while any(apt and apt in f"{candidate:.1f}" for apt in forbidden_apts):
        candidate = round(candidate + 0.1, 1)
    return candidate


def _extract_turn_response_text(events: list[Event]) -> str:
    """Extrai a resposta textual final do turno ou mensagem de fallback da última tool."""
    model_texts: list[str] = []
    fallback_tool_messages: list[str] = []

    for event in events:
        if getattr(event, "partial", False):
            continue
        if event.author != "user":
            text = _extract_event_text(event)
            if text:
                model_texts.append(text)
        for fr in event.get_function_responses():
            if isinstance(fr.response, dict):
                msg = fr.response.get("mensagem") or fr.response.get("output")
                if isinstance(msg, str) and msg.strip():
                    fallback_tool_messages.append(msg.strip())

    if model_texts:
        return model_texts[-1]
    if fallback_tool_messages:
        return fallback_tool_messages[-1]
    return "Solicitação processada pelo Assistente Virtual do Residencial Aurora."


class AssistantService:
    """Serviço de aplicação que integra `Runner`, `SqliteSessionService` e repositórios SQLite."""

    def __init__(
        self,
        *,
        db_path: str | Path | None = None,
        data_dir: str | Path | None = None,
        model: str | BaseLlm | None = None,
    ) -> None:
        settings = load_settings()
        if settings.google_api_key:
            os.environ.setdefault("GOOGLE_API_KEY", settings.google_api_key)
        self._db_path = Path(db_path) if db_path is not None else settings.resolved_db_path
        self._data_dir = Path(data_dir) if data_dir is not None else settings.resolved_data_dir
        self._model: str | BaseLlm = model if model is not None else settings.gemini_model

        self._db_path.parent.mkdir(parents=True, exist_ok=True)

        self._catalog = Catalog.load(self._data_dir)
        self._regulation_indexer = RegulationIndexer.load(self._data_dir / "regulamento.md")
        self._reservas_repo = ReservasRepository(self._db_path)
        self._visitantes_repo = VisitantesRepository(self._db_path)
        self._confirmacoes_repo = ConfirmacoesRepository(self._db_path)

        self._session_service = AuroraSqliteSessionService(db_path=str(self._db_path))
        self._root_agent = build_root_agent(
            model=self._model,
            catalog=self._catalog,
            reservas_repo=self._reservas_repo,
            visitantes_repo=self._visitantes_repo,
            regulation_indexer=self._regulation_indexer,
        )
        self._runner = Runner(
            app_name=APP_NAME,
            agent=self._root_agent,
            session_service=self._session_service,
        )
        self._initialized = False

    @property
    def db_path(self) -> Path:
        return self._db_path

    @property
    def data_dir(self) -> Path:
        return self._data_dir

    @property
    def catalog(self) -> Catalog:
        return self._catalog

    @property
    def reservas_repo(self) -> ReservasRepository:
        return self._reservas_repo

    @property
    def visitantes_repo(self) -> VisitantesRepository:
        return self._visitantes_repo

    @property
    def confirmacoes_repo(self) -> ConfirmacoesRepository:
        return self._confirmacoes_repo

    async def initialize(self) -> None:
        """Inicializa o schema SQLite e executa o seed idempotente se necessário."""
        if not self._initialized:
            await seed_if_empty(self._db_path, self._data_dir)
            self._initialized = True

    async def close(self) -> None:
        """Libera recursos do `Runner` e do `SqliteSessionService`."""
        await self._runner.close()
        await self._session_service.close()

    def _validate_apartamento(self, apartamento: str) -> str:
        normalized = apartamento.strip() if isinstance(apartamento, str) else ""
        if not normalized or not self._catalog.apartment_exists(normalized):
            raise ApartmentNotFoundError(apartamento)
        return normalized

    async def _get_required_session(self, session_id: str) -> Session:
        normalized_id = session_id.strip() if isinstance(session_id, str) else ""
        if not normalized_id:
            raise SessionNotFoundDomainError(session_id)
        session = await self._session_service.get_session(
            app_name=APP_NAME,
            user_id=DEFAULT_USER_ID,
            session_id=normalized_id,
        )
        if session is None:
            raise SessionNotFoundDomainError(session_id)
        return session

    async def _sync_pending_confirmations(
        self,
        *,
        session_id: str,
        apartamento: str,
        events: list[Event],
    ) -> None:
        """Sincroniza eventos `adk_request_confirmation` emitidos no turno com `confirmacoes`."""
        existing_pending = await self._confirmacoes_repo.list_pending_by_session(session_id)
        pending_signatures = {
            (rec.acao, tuple(sorted((k, str(v)) for k, v in rec.detalhes.items())))
            for rec in existing_pending
        }

        for event in events:
            for fc in event.get_function_calls():
                if fc.name != REQUEST_CONFIRMATION_FUNCTION_CALL_NAME or not fc.id:
                    continue

                existing_by_id = await self._confirmacoes_repo.get_by_id(fc.id)
                if existing_by_id is not None:
                    continue

                raw_args = fc.args if isinstance(fc.args, dict) else {}
                tool_conf = raw_args.get("toolConfirmation")
                tool_conf_dict = tool_conf if isinstance(tool_conf, dict) else {}
                payload = tool_conf_dict.get("payload")
                payload_dict = payload if isinstance(payload, dict) else {}

                orig_call = raw_args.get("originalFunctionCall")
                orig_call_dict = orig_call if isinstance(orig_call, dict) else {}

                acao = str(payload_dict.get("acao") or orig_call_dict.get("name") or "").strip()
                raw_detalhes = payload_dict.get("detalhes")
                if not isinstance(raw_detalhes, dict):
                    orig_args = orig_call_dict.get("args")
                    raw_detalhes = dict(orig_args) if isinstance(orig_args, dict) else {}
                else:
                    raw_detalhes = dict(raw_detalhes)

                if not acao:
                    continue

                signature = (
                    acao,
                    tuple(sorted((k, str(v)) for k, v in raw_detalhes.items())),
                )
                if signature in pending_signatures:
                    continue

                await self._confirmacoes_repo.ensure_pending(
                    confirmation_id=fc.id,
                    session_id=session_id,
                    apartamento=apartamento,
                    acao=acao,
                    detalhes=raw_detalhes,
                )
                pending_signatures.add(signature)

    async def create_session(self, apartamento: str) -> dict[str, str]:
        """Cria uma sessão persistente vinculada ao apartamento validado."""
        await self.initialize()
        normalized_apt = self._validate_apartamento(apartamento)
        session = await self._session_service.create_session(
            app_name=APP_NAME,
            user_id=DEFAULT_USER_ID,
            state={"apartamento": normalized_apt},
        )
        return {
            "session_id": session.id,
            "apartamento": normalized_apt,
        }

    async def send_message(self, session_id: str, mensagem: str) -> dict[str, Any]:
        """Envia uma mensagem de chat na sessão sem jamais aprovar confirmações pendentes."""
        await self.initialize()
        session = await self._get_required_session(session_id)
        apartamento = str(session.state.get("apartamento", "")).strip()

        user_content = types.Content(
            role="user",
            parts=[types.Part.from_text(text=mensagem)],
        )
        turn_events: list[Event] = []
        async with aclosing(
            self._runner.run_async(
                user_id=DEFAULT_USER_ID,
                session_id=session.id,
                new_message=user_content,
            )
        ) as agen:
            async for event in agen:
                turn_events.append(event)

        await self._sync_pending_confirmations(
            session_id=session.id,
            apartamento=apartamento,
            events=turn_events,
        )

        raw_reply = _extract_turn_response_text(turn_events)
        policy = await build_guardrail_policy(
            current_apartamento=apartamento,
            catalog=self._catalog,
            db_path=self._db_path,
        )
        sanitized_reply = sanitize_text(raw_reply, policy)
        pending_records = await self._confirmacoes_repo.list_pending_by_session(session.id)

        return {
            "resposta": sanitized_reply,
            "confirmacoes_pendentes": [rec.to_pending_dict() for rec in pending_records],
        }

    async def resolve_confirmation(
        self,
        session_id: str,
        confirmation_id: str,
        aprovado: bool,
    ) -> dict[str, Any]:
        """Resolve atomicamente uma confirmação pendente (`aprovado=True|False`) via ADK."""
        await self.initialize()
        session = await self._get_required_session(session_id)
        apartamento = str(session.state.get("apartamento", "")).strip()

        resolved = await self._confirmacoes_repo.resolve_pending(
            confirmation_id=confirmation_id,
            session_id=session.id,
            aprovado=bool(aprovado),
        )
        if resolved is None:
            raise ConfirmationConflictError(confirmation_id)

        confirmation_content = types.Content(
            role="user",
            parts=[
                types.Part(
                    function_response=types.FunctionResponse(
                        id=resolved.id,
                        name=REQUEST_CONFIRMATION_FUNCTION_CALL_NAME,
                        response={"confirmed": bool(aprovado)},
                    )
                )
            ],
        )

        turn_events: list[Event] = []
        async with aclosing(
            self._runner.run_async(
                user_id=DEFAULT_USER_ID,
                session_id=session.id,
                new_message=confirmation_content,
            )
        ) as agen:
            async for event in agen:
                turn_events.append(event)

        await self._sync_pending_confirmations(
            session_id=session.id,
            apartamento=apartamento,
            events=turn_events,
        )

        raw_reply = _extract_turn_response_text(turn_events)
        policy = await build_guardrail_policy(
            current_apartamento=apartamento,
            catalog=self._catalog,
            db_path=self._db_path,
        )
        sanitized_reply = sanitize_text(raw_reply, policy)
        pending_records = await self._confirmacoes_repo.list_pending_by_session(session.id)

        return {
            "resposta": sanitized_reply,
            "confirmacoes_pendentes": [rec.to_pending_dict() for rec in pending_records],
        }

    async def get_events(self, session_id: str) -> list[dict[str, Any]]:
        """Retorna os eventos persistidos da sessão em ordem cronológica e higienizados."""
        await self.initialize()
        session = await self._get_required_session(session_id)
        apartamento = str(session.state.get("apartamento", "")).strip()
        policy = await build_guardrail_policy(
            current_apartamento=apartamento,
            catalog=self._catalog,
            db_path=self._db_path,
        )

        serialized_events: list[dict[str, Any]] = []
        prev_ts = 0.0
        forbidden_apts = policy.other_apartment_numbers
        for event in session.events:
            safe_ts = _safe_timestamp(
                float(event.timestamp),
                prev_ts,
                forbidden_apts,
            )
            prev_ts = safe_ts
            tool_calls = [
                {
                    "id": _safe_event_id(str(fc.id or ""), forbidden_apts),
                    "name": str(fc.name or ""),
                    "args": sanitize_structure(
                        dict(fc.args) if isinstance(fc.args, dict) else {},
                        policy,
                    ),
                }
                for fc in event.get_function_calls()
            ]
            tool_responses = [
                {
                    "id": _safe_event_id(str(fr.id or ""), forbidden_apts),
                    "name": str(fr.name or ""),
                    "response": sanitize_structure(
                        dict(fr.response)
                        if isinstance(fr.response, dict)
                        else {"result": fr.response},
                        policy,
                    ),
                }
                for fr in event.get_function_responses()
            ]
            serialized_events.append(
                {
                    "id": _safe_event_id(str(event.id), forbidden_apts),
                    "author": str(event.author),
                    "timestamp": safe_ts,
                    "text": sanitize_text(_extract_event_text(event), policy),
                    "tool_calls": tool_calls,
                    "tool_responses": tool_responses,
                }
            )

        return serialized_events

    async def list_apartment_reservas(self, numero: str) -> list[dict[str, str]]:
        """Lista as reservas ativas do apartamento (`GET /apartamentos/{numero}/reservas`)."""
        await self.initialize()
        normalized_apt = self._validate_apartamento(numero)
        records = await self._reservas_repo.list_by_apartamento(normalized_apt, status="ativa")
        return [rec.to_public_dict() for rec in records]

    async def list_apartment_visitantes(self, numero: str) -> list[dict[str, str]]:
        """Lista os visitantes públicos do apartamento (`GET /apartamentos/{numero}/visitantes`)."""
        await self.initialize()
        normalized_apt = self._validate_apartamento(numero)
        records = await self._visitantes_repo.list_by_apartamento(normalized_apt)
        return [rec.to_public_dict() for rec in records]
