"""Conexões assíncronas `aiosqlite` em modo `WAL` e DDL do banco de domínio."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

import aiosqlite

DOMAIN_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS reservas (
    codigo TEXT PRIMARY KEY,
    apartamento TEXT NOT NULL,
    area TEXT NOT NULL,
    data TEXT NOT NULL,
    taxa REAL NOT NULL CHECK (taxa >= 0),
    status TEXT NOT NULL CHECK (status IN ('ativa', 'cancelada')),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE UNIQUE INDEX IF NOT EXISTS uq_reservas_area_data_ativa
    ON reservas(area, data)
    WHERE status = 'ativa';

CREATE INDEX IF NOT EXISTS idx_reservas_apartamento
    ON reservas(apartamento);

CREATE TABLE IF NOT EXISTS reserva_sequencia (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    ultimo_numero INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS visitantes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    apartamento TEXT NOT NULL,
    nome TEXT NOT NULL CHECK (length(trim(nome)) > 0),
    data TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_visitantes_apartamento
    ON visitantes(apartamento);

CREATE TABLE IF NOT EXISTS confirmacoes (
    id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL,
    apartamento TEXT NOT NULL,
    acao TEXT NOT NULL,
    detalhes_json TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('pendente', 'aprovada', 'negada')),
    created_at TEXT NOT NULL,
    resolved_at TEXT
);

CREATE INDEX IF NOT EXISTS idx_confirmacoes_session_status
    ON confirmacoes(session_id, status);
"""


@asynccontextmanager
async def open_db(db_path: str | Path) -> AsyncIterator[aiosqlite.Connection]:
    """Abre conexão `aiosqlite` configurada com `WAL`, `busy_timeout=5000` e `foreign_keys=ON`."""
    resolved = Path(db_path)
    resolved.parent.mkdir(parents=True, exist_ok=True)
    async with aiosqlite.connect(str(resolved), timeout=10.0) as db:
        db.row_factory = aiosqlite.Row
        await db.execute("PRAGMA journal_mode=WAL;")
        await db.execute("PRAGMA busy_timeout=5000;")
        await db.execute("PRAGMA foreign_keys=ON;")
        yield db


async def init_database(db_path: str | Path) -> None:
    """Garante a criação idempotente de todas as tabelas e índices de domínio no SQLite."""
    async with open_db(db_path) as db:
        await db.executescript(DOMAIN_SCHEMA_SQL)
        await db.commit()
