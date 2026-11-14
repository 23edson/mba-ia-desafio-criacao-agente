"""Carga inicial idempotente e restauração integral a partir de `dados/` (somente leitura)."""

from __future__ import annotations

import json
import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import aiosqlite

from src.catalog import Catalog
from src.config import PROJECT_ROOT
from src.storage.database import init_database, open_db

_RSV_CODE_RE = re.compile(r"^RSV-(\d+)$")
_ADK_TABLES_DELETE_ORDER = ("events", "sessions", "user_states", "app_states")


def _utc_now_iso() -> str:
    return datetime.now(UTC).isoformat()


def _extract_rsv_number(codigo: str) -> int:
    match = _RSV_CODE_RE.match(codigo.strip())
    if match is None:
        raise ValueError(f"Código de reserva inválido no seed: {codigo!r}")
    return int(match.group(1))


def _load_seed_payloads(
    data_dir: str | Path | None = None,
) -> tuple[Catalog, list[dict[str, Any]], list[dict[str, Any]], int]:
    """Lê `reservas.json` e `visitantes.json` em modo estritamente somente leitura."""
    resolved_dir = Path(data_dir) if data_dir is not None else PROJECT_ROOT / "dados"
    catalog = Catalog.load(resolved_dir)

    reservas_path = resolved_dir / "reservas.json"
    visitantes_path = resolved_dir / "visitantes.json"

    with reservas_path.open(mode="r", encoding="utf-8") as res_file:
        raw_reservas: list[dict[str, Any]] = json.load(res_file)

    with visitantes_path.open(mode="r", encoding="utf-8") as vis_file:
        raw_visitantes: list[dict[str, Any]] = json.load(vis_file)

    max_number = 0
    validated_reservas: list[dict[str, Any]] = []
    for item in raw_reservas:
        codigo = str(item["codigo"]).strip()
        apartamento = str(item["apartamento"]).strip()
        area_id = str(item["area"]).strip()
        data = str(item["data"]).strip()

        if not catalog.apartment_exists(apartamento):
            raise ValueError(f"Apartamento desconhecido em reservas.json: {apartamento!r}")
        area_info = catalog.get_area(area_id)
        if area_info is None:
            raise ValueError(f"Área desconhecida em reservas.json: {area_id!r}")

        num = _extract_rsv_number(codigo)
        if num > max_number:
            max_number = num

        validated_reservas.append(
            {
                "codigo": codigo,
                "apartamento": apartamento,
                "area": area_info.id,
                "data": data,
                "taxa": float(area_info.taxa),
            }
        )

    validated_visitantes: list[dict[str, Any]] = []
    for item in raw_visitantes:
        apartamento = str(item["apartamento"]).strip()
        nome = str(item["nome"]).strip()
        data = str(item["data"]).strip()
        if not catalog.apartment_exists(apartamento):
            raise ValueError(f"Apartamento desconhecido em visitantes.json: {apartamento!r}")
        if not nome:
            raise ValueError("Nome de visitante vazio em visitantes.json")
        validated_visitantes.append(
            {
                "apartamento": apartamento,
                "nome": nome,
                "data": data,
            }
        )

    return catalog, validated_reservas, validated_visitantes, max_number


async def _insert_seed_records(
    db: aiosqlite.Connection,
    reservas: list[dict[str, Any]],
    visitantes: list[dict[str, Any]],
    max_number: int,
    timestamp: str,
) -> None:
    """Insere os registros iniciais de reservas, visitantes e sequência na transação ativa."""
    for item in reservas:
        await db.execute(
            """
            INSERT INTO reservas (
                codigo, apartamento, area, data, taxa, status, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, 'ativa', ?, ?)
            """,
            (
                item["codigo"],
                item["apartamento"],
                item["area"],
                item["data"],
                item["taxa"],
                timestamp,
                timestamp,
            ),
        )

    for vis in visitantes:
        await db.execute(
            """
            INSERT INTO visitantes (apartamento, nome, data, created_at)
            VALUES (?, ?, ?, ?)
            """,
            (vis["apartamento"], vis["nome"], vis["data"], timestamp),
        )

    await db.execute(
        "INSERT INTO reserva_sequencia (id, ultimo_numero) VALUES (1, ?)",
        (max_number,),
    )


async def seed_if_empty(
    db_path: str | Path,
    data_dir: str | Path | None = None,
) -> bool:
    """Popula o SQLite apenas se ainda não inicializado, preservando estado no reinício."""
    await init_database(db_path)
    _, reservas, visitantes, max_number = _load_seed_payloads(data_dir)
    now = _utc_now_iso()

    async with open_db(db_path) as db:
        try:
            await db.execute("BEGIN IMMEDIATE")
            async with db.execute("SELECT 1 FROM reserva_sequencia WHERE id = 1") as cursor:
                already_seeded = await cursor.fetchone() is not None

            if already_seeded:
                await db.rollback()
                return False

            await _insert_seed_records(db, reservas, visitantes, max_number, now)
            await db.commit()
            return True
        except BaseException:
            await db.rollback()
            raise


async def restore_initial_state(
    db_path: str | Path,
    data_dir: str | Path | None = None,
) -> None:
    """Restaura tabelas de domínio, sessões ADK e `reserva_sequencia` a partir de `dados/`."""
    await init_database(db_path)
    _, reservas, visitantes, max_number = _load_seed_payloads(data_dir)
    now = _utc_now_iso()

    async with open_db(db_path) as db:
        try:
            await db.execute("BEGIN IMMEDIATE")

            async with db.execute("SELECT name FROM sqlite_master WHERE type = 'table'") as cursor:
                existing_tables = {str(row["name"]) for row in await cursor.fetchall()}

            for adk_table in _ADK_TABLES_DELETE_ORDER:
                if adk_table in existing_tables:
                    await db.execute(f"DELETE FROM {adk_table}")

            await db.execute("DELETE FROM confirmacoes")
            await db.execute("DELETE FROM visitantes")
            await db.execute("DELETE FROM reservas")
            await db.execute("DELETE FROM reserva_sequencia")

            if "sqlite_sequence" in existing_tables:
                await db.execute("DELETE FROM sqlite_sequence WHERE name = 'visitantes'")

            await _insert_seed_records(db, reservas, visitantes, max_number, now)
            await db.commit()
        except BaseException:
            await db.rollback()
            raise
