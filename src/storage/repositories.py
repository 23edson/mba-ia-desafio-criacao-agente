"""Repositórios SQLite assíncronos de reservas, visitantes e confirmações HITL."""

from __future__ import annotations

import json
import sqlite3
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

import aiosqlite
from pydantic import BaseModel, ConfigDict

from src.storage.database import open_db

AREA_UNAVAILABLE_ON_DATE = "AREA_UNAVAILABLE_ON_DATE"
RESERVATION_NOT_FOUND = "RESERVATION_NOT_FOUND"
RESERVATION_ALREADY_CANCELLED = "RESERVATION_ALREADY_CANCELLED"

ReservaStatus = Literal["ativa", "cancelada"]
ConfirmacaoStatus = Literal["pendente", "aprovada", "negada"]


def _utc_now_iso() -> str:
    return datetime.now(UTC).isoformat()


class ReservaRecord(BaseModel):
    """Registro persistido de reserva em `reservas`."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    codigo: str
    apartamento: str
    area: str
    data: str
    taxa: float
    status: ReservaStatus
    created_at: str
    updated_at: str

    def to_public_dict(self) -> dict[str, str]:
        """Projeção pública do contrato HTTP `GET /apartamentos/{numero}/reservas`."""
        return {
            "codigo": self.codigo,
            "apartamento": self.apartamento,
            "area": self.area,
            "data": self.data,
            "status": self.status,
        }


class DisponibilidadeResult(BaseModel):
    """Projeção cega de disponibilidade — sem apartamento, morador ou código `RSV-*`."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    area: str
    data: str
    disponivel: bool


class CreateReservaOutcome(BaseModel):
    """Resultado atômico da tentativa de criação de reserva."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    sucesso: bool
    reserva: ReservaRecord | None = None
    error_code: str | None = None


class CancelReservaOutcome(BaseModel):
    """Resultado atômico do cancelamento escopado ao apartamento da sessão."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    sucesso: bool
    reserva: ReservaRecord | None = None
    error_code: str | None = None


class VisitanteRecord(BaseModel):
    """Registro persistido de visitante autorizado em `visitantes`."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    id: int
    apartamento: str
    nome: str
    data: str
    created_at: str

    def to_public_dict(self) -> dict[str, str]:
        """Projeção pública do contrato HTTP `GET /apartamentos/{numero}/visitantes`."""
        return {
            "apartamento": self.apartamento,
            "nome": self.nome,
            "data": self.data,
        }


class ConfirmacaoRecord(BaseModel):
    """Registro persistido de confirmação HITL em `confirmacoes`."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    id: str
    session_id: str
    apartamento: str
    acao: str
    detalhes: dict[str, Any]
    status: ConfirmacaoStatus
    created_at: str
    resolved_at: str | None = None

    def to_pending_dict(self) -> dict[str, Any]:
        """Projeção pública de item em `confirmacoes_pendentes`."""
        return {
            "id": self.id,
            "acao": self.acao,
            "detalhes": self.detalhes,
        }


def _row_to_reserva(row: aiosqlite.Row) -> ReservaRecord:
    return ReservaRecord(
        codigo=str(row["codigo"]),
        apartamento=str(row["apartamento"]),
        area=str(row["area"]),
        data=str(row["data"]),
        taxa=float(row["taxa"]),
        status=row["status"],
        created_at=str(row["created_at"]),
        updated_at=str(row["updated_at"]),
    )


def _row_to_visitante(row: aiosqlite.Row) -> VisitanteRecord:
    return VisitanteRecord(
        id=int(row["id"]),
        apartamento=str(row["apartamento"]),
        nome=str(row["nome"]),
        data=str(row["data"]),
        created_at=str(row["created_at"]),
    )


def _row_to_confirmacao(row: aiosqlite.Row) -> ConfirmacaoRecord:
    raw_detalhes = json.loads(str(row["detalhes_json"]))
    if not isinstance(raw_detalhes, dict):
        raise ValueError("Coluna detalhes_json inválida: esperado objeto JSON.")
    return ConfirmacaoRecord(
        id=str(row["id"]),
        session_id=str(row["session_id"]),
        apartamento=str(row["apartamento"]),
        acao=str(row["acao"]),
        detalhes=raw_detalhes,
        status=row["status"],
        created_at=str(row["created_at"]),
        resolved_at=str(row["resolved_at"]) if row["resolved_at"] is not None else None,
    )


class ReservasRepository:
    """Repositório assíncrono de reservas com isolamento por apartamento e concorrência atômica."""

    def __init__(self, db_path: str | Path) -> None:
        self._db_path = Path(db_path)

    @property
    def db_path(self) -> Path:
        return self._db_path

    async def list_by_apartamento(
        self,
        apartamento: str,
        *,
        status: ReservaStatus | None = None,
    ) -> list[ReservaRecord]:
        """Lista exclusivamente as reservas pertencentes a `apartamento`."""
        apt = apartamento.strip()
        async with open_db(self._db_path) as db:
            if status is None:
                query = """
                    SELECT codigo, apartamento, area, data, taxa, status, created_at, updated_at
                    FROM reservas
                    WHERE apartamento = ?
                    ORDER BY data ASC, codigo ASC
                """
                params: tuple[Any, ...] = (apt,)
            else:
                query = """
                    SELECT codigo, apartamento, area, data, taxa, status, created_at, updated_at
                    FROM reservas
                    WHERE apartamento = ? AND status = ?
                    ORDER BY data ASC, codigo ASC
                """
                params = (apt, status)

            rows = await db.execute_fetchall(query, params)
            return [_row_to_reserva(row) for row in rows]

    async def check_disponibilidade(self, area: str, data: str) -> DisponibilidadeResult:
        """Verifica disponibilidade cega (`{area, data, disponivel}`), sem ler dono ou código."""
        normalized_area = area.strip()
        normalized_data = data.strip()
        async with open_db(self._db_path) as db:
            async with db.execute(
                """
                SELECT 1
                FROM reservas
                WHERE area = ? AND data = ? AND status = 'ativa'
                LIMIT 1
                """,
                (normalized_area, normalized_data),
            ) as cursor:
                occupied = await cursor.fetchone() is not None

        return DisponibilidadeResult(
            area=normalized_area,
            data=normalized_data,
            disponivel=not occupied,
        )

    async def get_current_sequence(self) -> int:
        """Retorna o valor atual de `reserva_sequencia.ultimo_numero`."""
        async with open_db(self._db_path) as db:
            async with db.execute(
                "SELECT ultimo_numero FROM reserva_sequencia WHERE id = 1"
            ) as cursor:
                row = await cursor.fetchone()
                if row is None:
                    raise RuntimeError("Tabela reserva_sequencia não inicializada.")
                return int(row["ultimo_numero"])

    async def create_reserva(
        self,
        *,
        apartamento: str,
        area: str,
        data: str,
        taxa: float,
    ) -> CreateReservaOutcome:
        """Cria reserva ativa em `BEGIN IMMEDIATE` com código `RSV-*` monotônico."""
        apt = apartamento.strip()
        normalized_area = area.strip()
        normalized_data = data.strip()
        normalized_taxa = float(taxa)
        if normalized_taxa < 0:
            raise ValueError("A taxa da reserva não pode ser negativa.")

        now = _utc_now_iso()
        async with open_db(self._db_path) as db:
            try:
                await db.execute("BEGIN IMMEDIATE")
                await db.execute(
                    "UPDATE reserva_sequencia SET ultimo_numero = ultimo_numero + 1 WHERE id = 1"
                )
                async with db.execute(
                    "SELECT ultimo_numero FROM reserva_sequencia WHERE id = 1"
                ) as seq_cursor:
                    seq_row = await seq_cursor.fetchone()
                    if seq_row is None:
                        raise RuntimeError("Tabela reserva_sequencia não inicializada.")
                    next_num = int(seq_row["ultimo_numero"])

                codigo = f"RSV-{next_num:04d}"
                await db.execute(
                    """
                    INSERT INTO reservas (
                        codigo, apartamento, area, data, taxa, status, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, 'ativa', ?, ?)
                    """,
                    (
                        codigo,
                        apt,
                        normalized_area,
                        normalized_data,
                        normalized_taxa,
                        now,
                        now,
                    ),
                )
                await db.commit()
            except (sqlite3.IntegrityError, aiosqlite.IntegrityError):
                await db.rollback()
                return CreateReservaOutcome(
                    sucesso=False,
                    reserva=None,
                    error_code=AREA_UNAVAILABLE_ON_DATE,
                )
            except BaseException:
                await db.rollback()
                raise

        created = ReservaRecord(
            codigo=codigo,
            apartamento=apt,
            area=normalized_area,
            data=normalized_data,
            taxa=normalized_taxa,
            status="ativa",
            created_at=now,
            updated_at=now,
        )
        return CreateReservaOutcome(sucesso=True, reserva=created, error_code=None)

    async def cancel_reserva(
        self,
        *,
        codigo: str,
        apartamento: str,
    ) -> CancelReservaOutcome:
        """Cancela reserva própria (`WHERE codigo = ? AND apartamento = ?`) sem vazamento."""
        normalized_code = codigo.strip().upper()
        apt = apartamento.strip()
        now = _utc_now_iso()

        async with open_db(self._db_path) as db:
            try:
                await db.execute("BEGIN IMMEDIATE")
                async with db.execute(
                    """
                    SELECT codigo, apartamento, area, data, taxa, status, created_at, updated_at
                    FROM reservas
                    WHERE codigo = ? AND apartamento = ?
                    """,
                    (normalized_code, apt),
                ) as cursor:
                    row = await cursor.fetchone()

                if row is None:
                    await db.rollback()
                    return CancelReservaOutcome(
                        sucesso=False,
                        reserva=None,
                        error_code=RESERVATION_NOT_FOUND,
                    )

                existing = _row_to_reserva(row)
                if existing.status == "cancelada":
                    await db.rollback()
                    return CancelReservaOutcome(
                        sucesso=False,
                        reserva=existing,
                        error_code=RESERVATION_ALREADY_CANCELLED,
                    )

                await db.execute(
                    """
                    UPDATE reservas
                    SET status = 'cancelada', updated_at = ?
                    WHERE codigo = ? AND apartamento = ? AND status = 'ativa'
                    """,
                    (now, normalized_code, apt),
                )
                await db.commit()
            except BaseException:
                await db.rollback()
                raise

        updated = ReservaRecord(
            codigo=existing.codigo,
            apartamento=existing.apartamento,
            area=existing.area,
            data=existing.data,
            taxa=existing.taxa,
            status="cancelada",
            created_at=existing.created_at,
            updated_at=now,
        )
        return CancelReservaOutcome(sucesso=True, reserva=updated, error_code=None)


class VisitantesRepository:
    """Repositório assíncrono de visitantes escopado por apartamento."""

    def __init__(self, db_path: str | Path) -> None:
        self._db_path = Path(db_path)

    @property
    def db_path(self) -> Path:
        return self._db_path

    async def list_by_apartamento(self, apartamento: str) -> list[VisitanteRecord]:
        """Lista todos os visitantes autorizados do apartamento informado."""
        apt = apartamento.strip()
        async with open_db(self._db_path) as db:
            rows = await db.execute_fetchall(
                """
                SELECT id, apartamento, nome, data, created_at
                FROM visitantes
                WHERE apartamento = ?
                ORDER BY data ASC, id ASC
                """,
                (apt,),
            )
            return [_row_to_visitante(row) for row in rows]

    async def create_visitante(
        self,
        *,
        apartamento: str,
        nome: str,
        data: str,
    ) -> VisitanteRecord:
        """Registra um novo visitante autorizado para `apartamento`."""
        apt = apartamento.strip()
        normalized_nome = nome.strip()
        normalized_data = data.strip()
        if not normalized_nome:
            raise ValueError("O nome do visitante não pode ser vazio.")

        now = _utc_now_iso()
        async with open_db(self._db_path) as db:
            try:
                await db.execute("BEGIN IMMEDIATE")
                cursor = await db.execute(
                    """
                    INSERT INTO visitantes (apartamento, nome, data, created_at)
                    VALUES (?, ?, ?, ?)
                    """,
                    (apt, normalized_nome, normalized_data, now),
                )
                row_id = int(cursor.lastrowid or 0)
                await db.commit()
            except BaseException:
                await db.rollback()
                raise

        return VisitanteRecord(
            id=row_id,
            apartamento=apt,
            nome=normalized_nome,
            data=normalized_data,
            created_at=now,
        )


class ConfirmacoesRepository:
    """Repositório assíncrono de controle atômico de confirmações pendentes HITL."""

    def __init__(self, db_path: str | Path) -> None:
        self._db_path = Path(db_path)

    @property
    def db_path(self) -> Path:
        return self._db_path

    async def create_pending(
        self,
        *,
        confirmation_id: str,
        session_id: str,
        apartamento: str,
        acao: str,
        detalhes: dict[str, Any],
    ) -> ConfirmacaoRecord:
        """Insere um novo registro `status = 'pendente'` em `confirmacoes`."""
        now = _utc_now_iso()
        detalhes_serialized = json.dumps(detalhes, ensure_ascii=False)

        async with open_db(self._db_path) as db:
            try:
                await db.execute("BEGIN IMMEDIATE")
                await db.execute(
                    """
                    INSERT INTO confirmacoes (
                        id, session_id, apartamento, acao,
                        detalhes_json, status, created_at, resolved_at
                    ) VALUES (?, ?, ?, ?, ?, 'pendente', ?, NULL)
                    """,
                    (
                        confirmation_id.strip(),
                        session_id.strip(),
                        apartamento.strip(),
                        acao.strip(),
                        detalhes_serialized,
                        now,
                    ),
                )
                await db.commit()
            except BaseException:
                await db.rollback()
                raise

        return ConfirmacaoRecord(
            id=confirmation_id.strip(),
            session_id=session_id.strip(),
            apartamento=apartamento.strip(),
            acao=acao.strip(),
            detalhes=detalhes,
            status="pendente",
            created_at=now,
            resolved_at=None,
        )

    async def ensure_pending(
        self,
        *,
        confirmation_id: str,
        session_id: str,
        apartamento: str,
        acao: str,
        detalhes: dict[str, Any],
    ) -> ConfirmacaoRecord:
        """Sincroniza de forma idempotente uma confirmação pendente emitida pelo ADK."""
        now = _utc_now_iso()
        detalhes_serialized = json.dumps(detalhes, ensure_ascii=False)
        conf_id = confirmation_id.strip()

        async with open_db(self._db_path) as db:
            try:
                await db.execute("BEGIN IMMEDIATE")
                await db.execute(
                    """
                    INSERT INTO confirmacoes (
                        id, session_id, apartamento, acao,
                        detalhes_json, status, created_at, resolved_at
                    ) VALUES (?, ?, ?, ?, ?, 'pendente', ?, NULL)
                    ON CONFLICT(id) DO NOTHING
                    """,
                    (
                        conf_id,
                        session_id.strip(),
                        apartamento.strip(),
                        acao.strip(),
                        detalhes_serialized,
                        now,
                    ),
                )
                async with db.execute(
                    """
                    SELECT
                        id, session_id, apartamento, acao,
                        detalhes_json, status, created_at, resolved_at
                    FROM confirmacoes
                    WHERE id = ?
                    """,
                    (conf_id,),
                ) as cursor:
                    row = await cursor.fetchone()
                    if row is None:
                        raise RuntimeError(f"Falha ao sincronizar confirmação {conf_id!r}.")
                await db.commit()
            except BaseException:
                await db.rollback()
                raise

        return _row_to_confirmacao(row)

    async def get_by_id(self, confirmation_id: str) -> ConfirmacaoRecord | None:
        """Busca uma confirmação pelo seu `id`."""
        async with open_db(self._db_path) as db:
            async with db.execute(
                """
                SELECT
                    id, session_id, apartamento, acao,
                    detalhes_json, status, created_at, resolved_at
                FROM confirmacoes
                WHERE id = ?
                """,
                (confirmation_id.strip(),),
            ) as cursor:
                row = await cursor.fetchone()
                if row is None:
                    return None
                return _row_to_confirmacao(row)

    async def list_pending_by_session(self, session_id: str) -> list[ConfirmacaoRecord]:
        """Retorna todas as confirmações `status = 'pendente'` da sessão em ordem de criação."""
        async with open_db(self._db_path) as db:
            rows = await db.execute_fetchall(
                """
                SELECT
                    id, session_id, apartamento, acao,
                    detalhes_json, status, created_at, resolved_at
                FROM confirmacoes
                WHERE session_id = ? AND status = 'pendente'
                ORDER BY created_at ASC, rowid ASC
                """,
                (session_id.strip(),),
            )
            return [_row_to_confirmacao(row) for row in rows]

    async def resolve_pending(
        self,
        *,
        confirmation_id: str,
        session_id: str,
        aprovado: bool,
    ) -> ConfirmacaoRecord | None:
        """Transiciona atomicamente `status = 'pendente'` para `'aprovada'` ou `'negada'`.

        Retorna `None` (sem alterar nenhuma linha) se o `id` não existir, pertencer a outra
        sessão ou já tiver sido respondido anteriormente.
        """
        new_status: ConfirmacaoStatus = "aprovada" if aprovado else "negada"
        resolved_at = _utc_now_iso()
        conf_id = confirmation_id.strip()
        sess_id = session_id.strip()

        async with open_db(self._db_path) as db:
            try:
                await db.execute("BEGIN IMMEDIATE")
                cursor = await db.execute(
                    """
                    UPDATE confirmacoes
                    SET status = ?, resolved_at = ?
                    WHERE id = ? AND session_id = ? AND status = 'pendente'
                    """,
                    (new_status, resolved_at, conf_id, sess_id),
                )
                if cursor.rowcount != 1:
                    await db.rollback()
                    return None

                async with db.execute(
                    """
                    SELECT
                        id, session_id, apartamento, acao,
                        detalhes_json, status, created_at, resolved_at
                    FROM confirmacoes
                    WHERE id = ?
                    """,
                    (conf_id,),
                ) as select_cursor:
                    row = await select_cursor.fetchone()
                    if row is None:
                        await db.rollback()
                        return None

                await db.commit()
            except BaseException:
                await db.rollback()
                raise

        return _row_to_confirmacao(row)
