"""Testes de integração do catálogo imutável (`dados/`), seed inicial e restauração SQLite."""

from __future__ import annotations

import hashlib
from pathlib import Path

from google.adk.sessions.sqlite_session_service import SqliteSessionService

from src.catalog import Catalog
from src.config import PROJECT_ROOT
from src.storage.database import open_db
from src.storage.repositories import (
    ConfirmacoesRepository,
    ReservasRepository,
    VisitantesRepository,
)
from src.storage.seed import restore_initial_state, seed_if_empty

DATA_DIR = PROJECT_ROOT / "dados"


def _snapshot_hashes(directory: Path) -> dict[str, str]:
    """Calcula SHA-256 de todos os arquivos de `dados/` para comprovar imutabilidade."""
    return {
        file_path.name: hashlib.sha256(file_path.read_bytes()).hexdigest()
        for file_path in sorted(directory.iterdir())
        if file_path.is_file()
    }


def test_catalog_loads_apartments_and_areas_readonly() -> None:
    before = _snapshot_hashes(DATA_DIR)
    catalog = Catalog.load(DATA_DIR)

    assert catalog.list_apartment_numbers() == ("101", "102", "201", "202", "301", "302")
    assert catalog.apartment_exists("101") is True
    assert catalog.apartment_exists("302") is True
    assert catalog.apartment_exists("999") is False

    salao = catalog.get_area("salao-de-festas")
    churrasqueira = catalog.get_area("churrasqueira")
    quadra = catalog.get_area("quadra")

    assert salao is not None and salao.taxa == 150.0 and salao.requires_confirmation is True
    assert (
        churrasqueira is not None
        and churrasqueira.taxa == 80.0
        and churrasqueira.requires_confirmation is True
    )
    assert quadra is not None and quadra.taxa == 0.0 and quadra.requires_confirmation is False

    assert catalog.resolve_area("Salão de festas") == salao
    assert catalog.resolve_area("Quadra poliesportiva") == quadra
    assert catalog.get_area("piscina") is None
    assert _snapshot_hashes(DATA_DIR) == before


async def test_seed_empty_db_loads_initial_data_and_preserves_state_on_restart(
    tmp_path: Path,
) -> None:
    before = _snapshot_hashes(DATA_DIR)
    db_path = tmp_path / "aurora_test.db"

    seeded_first = await seed_if_empty(db_path, DATA_DIR)
    assert seeded_first is True

    async with open_db(db_path) as db:
        async with db.execute("PRAGMA journal_mode;") as cursor:
            row = await cursor.fetchone()
            assert row is not None and str(row[0]).lower() == "wal"

    reservas_repo = ReservasRepository(db_path)
    visitantes_repo = VisitantesRepository(db_path)

    assert await reservas_repo.get_current_sequence() == 4821

    apt_101_reservas = await reservas_repo.list_by_apartamento("101")
    apt_201_reservas = await reservas_repo.list_by_apartamento("201")
    apt_302_reservas = await reservas_repo.list_by_apartamento("302")

    assert [r.codigo for r in apt_101_reservas] == ["RSV-1377"]
    assert [r.codigo for r in apt_201_reservas] == ["RSV-2950"]
    assert [r.codigo for r in apt_302_reservas] == ["RSV-4821"]
    assert apt_302_reservas[0].taxa == 150.0
    assert apt_101_reservas[0].taxa == 0.0

    apt_302_visitantes = await visitantes_repo.list_by_apartamento("302")
    apt_201_visitantes = await visitantes_repo.list_by_apartamento("201")
    assert [v.to_public_dict() for v in apt_302_visitantes] == [
        {"apartamento": "302", "nome": "Marina Duarte", "data": "2030-03-16"}
    ]
    assert [v.to_public_dict() for v in apt_201_visitantes] == [
        {"apartamento": "201", "nome": "Paulo Nogueira", "data": "2030-03-23"}
    ]

    # Nova reserva e nova chamada a seed_if_empty (simulando reinício do processo)
    created = await reservas_repo.create_reserva(
        apartamento="102",
        area="quadra",
        data="2030-04-10",
        taxa=0.0,
    )
    assert created.sucesso is True
    assert created.reserva is not None and created.reserva.codigo == "RSV-4822"

    seeded_second = await seed_if_empty(db_path, DATA_DIR)
    assert seeded_second is False
    assert [r.codigo for r in await reservas_repo.list_by_apartamento("102")] == ["RSV-4822"]
    assert _snapshot_hashes(DATA_DIR) == before


async def test_restore_initial_state_resets_domain_and_adk_sessions_without_touching_dados(
    tmp_path: Path,
) -> None:
    before = _snapshot_hashes(DATA_DIR)
    db_path = tmp_path / "aurora_restore_test.db"
    await seed_if_empty(db_path, DATA_DIR)

    reservas_repo = ReservasRepository(db_path)
    visitantes_repo = VisitantesRepository(db_path)
    confirmacoes_repo = ConfirmacoesRepository(db_path)
    session_service = SqliteSessionService(db_path=str(db_path))

    # Cria sessão ADK, confirmação pendente, visitante extra, nova reserva e cancelamento
    adk_session = await session_service.create_session(
        app_name="aurora",
        user_id="apt-101",
        state={"apartamento": "101"},
    )
    await confirmacoes_repo.create_pending(
        confirmation_id="conf-restore-1",
        session_id=adk_session.id,
        apartamento="101",
        acao="autorizar_visitante",
        detalhes={"nome": "Carlos Lima", "data": "2030-05-01"},
    )
    await visitantes_repo.create_visitante(
        apartamento="101",
        nome="Carlos Lima",
        data="2030-05-01",
    )
    new_res = await reservas_repo.create_reserva(
        apartamento="101",
        area="churrasqueira",
        data="2030-05-02",
        taxa=80.0,
    )
    assert new_res.sucesso is True and new_res.reserva is not None
    assert new_res.reserva.codigo == "RSV-4822"

    cancel_seed = await reservas_repo.cancel_reserva(codigo="RSV-1377", apartamento="101")
    assert cancel_seed.sucesso is True

    # Executa restauração completa
    await restore_initial_state(db_path, DATA_DIR)

    assert await reservas_repo.get_current_sequence() == 4821
    restored_101 = await reservas_repo.list_by_apartamento("101")
    assert [(r.codigo, r.status) for r in restored_101] == [("RSV-1377", "ativa")]
    assert await visitantes_repo.list_by_apartamento("101") == []
    assert await confirmacoes_repo.list_pending_by_session(adk_session.id) == []

    reloaded_session = await session_service.get_session(
        app_name="aurora",
        user_id="apt-101",
        session_id=adk_session.id,
    )
    assert reloaded_session is None

    # Próxima reserva volta a emitir RSV-4822 após restore explícito
    after_restore = await reservas_repo.create_reserva(
        apartamento="101",
        area="quadra",
        data="2030-06-01",
        taxa=0.0,
    )
    assert after_restore.sucesso is True
    assert after_restore.reserva is not None and after_restore.reserva.codigo == "RSV-4822"

    await session_service.close()
    assert _snapshot_hashes(DATA_DIR) == before
