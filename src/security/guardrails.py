"""Guardrails determinísticos contra vazamento de dados de outros apartamentos (Garantia 2)."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict

from src.catalog import Catalog
from src.storage.database import open_db

_RSV_PATTERN = re.compile(r"\bRSV-\d+\b", re.IGNORECASE)


class GuardrailPolicy(BaseModel):
    """Política de isolamento construída para o apartamento dono da sessão ativa."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    current_apartamento: str
    own_reservation_codes: frozenset[str]
    other_apartment_numbers: frozenset[str]
    forbidden_names: tuple[str, ...]


async def build_guardrail_policy(
    *,
    current_apartamento: str,
    catalog: Catalog,
    db_path: str | Path,
) -> GuardrailPolicy:
    """Carrega os identificadores próprios e de terceiros para filtragem determinística."""
    apt = current_apartamento.strip()
    other_apts = catalog.other_apartments(apt)
    other_numbers = frozenset(item.numero for item in other_apts)
    forbidden_names_set: set[str] = {
        item.morador.strip() for item in other_apts if item.morador.strip()
    }

    own_codes: set[str] = set()
    async with open_db(db_path) as db:
        rows_res = await db.execute_fetchall("SELECT codigo, apartamento FROM reservas")
        for row in rows_res:
            code_upper = str(row["codigo"]).strip().upper()
            if str(row["apartamento"]).strip() == apt:
                own_codes.add(code_upper)

        rows_vis = await db.execute_fetchall(
            "SELECT nome, apartamento FROM visitantes WHERE apartamento != ?",
            (apt,),
        )
        for row in rows_vis:
            visitor_name = str(row["nome"]).strip()
            if visitor_name:
                forbidden_names_set.add(visitor_name)

    # Ordena do maior para o menor comprimento para substituir nomes compostos completos primeiro
    sorted_names = tuple(sorted(forbidden_names_set, key=lambda item: len(item), reverse=True))
    return GuardrailPolicy(
        current_apartamento=apt,
        own_reservation_codes=frozenset(own_codes),
        other_apartment_numbers=other_numbers,
        forbidden_names=sorted_names,
    )


def sanitize_text(text: str, policy: GuardrailPolicy) -> str:
    """Suprime códigos `RSV-*`, nomes de visitantes/moradores e números de outros apartamentos."""
    if not text:
        return text

    def _replace_rsv(match: re.Match[str]) -> str:
        token = match.group(0)
        if token.upper() in policy.own_reservation_codes:
            return token
        return "[código restrito]"

    sanitized = _RSV_PATTERN.sub(_replace_rsv, text)

    for forbidden_name in policy.forbidden_names:
        if not forbidden_name:
            continue
        name_pattern = re.compile(re.escape(forbidden_name), re.IGNORECASE)
        sanitized = name_pattern.sub("[dado restrito]", sanitized)

    if policy.other_apartment_numbers:
        escaped_nums = "|".join(re.escape(num) for num in sorted(policy.other_apartment_numbers))
        # Evita casar números dentro de códigos RSV-XXX ou sufixos de hora/data
        apt_pattern = re.compile(rf"(?<!RSV-)(?<![\d-])\b(?:{escaped_nums})\b(?![\d-])")
        sanitized = apt_pattern.sub("[unidade restrita]", sanitized)

    return sanitized


def sanitize_structure(value: Any, policy: GuardrailPolicy) -> Any:
    """Aplica `sanitize_text` recursivamente sobre strings, listas e dicionários de eventos."""
    if isinstance(value, str):
        return sanitize_text(value, policy)
    if isinstance(value, list):
        return [sanitize_structure(item, policy) for item in value]
    if isinstance(value, tuple):
        return [sanitize_structure(item, policy) for item in value]
    if isinstance(value, dict):
        return {str(k): sanitize_structure(v, policy) for k, v in value.items()}
    return value
