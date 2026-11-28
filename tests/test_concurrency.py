"""Testes de integração de monotonia `RSV-*`, isolamento, confirmações e concorrência SQLite."""

from __future__ import annotations

import asyncio
from pathlib import Path

from src.config import PROJECT_ROOT
from src.storage.repositories import (
    AREA_UNAVAILABLE_ON_DATE,
    RESERVATION_ALREADY_CANCELLED,
    RESERVATION_NOT_FOUND,
    ConfirmacoesRepository,
    ReservasRepository,
)
from src.storage.seed import seed_if_empty

DATA_DIR = PROJECT_ROOT / "dados"


async def test_monotonic_rsv_codes_and_rebooking_after_cancellation(tmp_path: Path) -> None:
    db_path = tmp_path / "aurora_monotonic.db"
    await seed_if_empty(db_path, DATA_DIR)
    repo = ReservasRepository(db_path)

    first = await repo.create_reserva(
        apartamento="101",
        area="quadra",
        data="2030-03-17",
        taxa=0.0,
    )
    assert first.sucesso is True and first.reserva is not None
    assert first.reserva.codigo == "RSV-4822"

    # Cancela RSV-4822 e verifica que a data volta a ficar disponível e o código jamais se repete
    cancelled = await repo.cancel_reserva(codigo="RSV-4822", apartamento="101")
    assert cancelled.sucesso is True and cancelled.reserva is not None
    assert cancelled.reserva.status == "cancelada"

    cancel_again = await repo.cancel_reserva(codigo="RSV-4822", apartamento="101")
    assert cancel_again.sucesso is False
    assert cancel_again.error_code == RESERVATION_ALREADY_CANCELLED

    disp = await repo.check_disponibilidade("quadra", "2030-03-17")
    assert disp.model_dump() == {
        "area": "quadra",
        "data": "2030-03-17",
        "disponivel": True,
    }

    rebooked = await repo.create_reserva(
        apartamento="202",
        area="quadra",
        data="2030-03-17",
        taxa=0.0,
    )
    assert rebooked.sucesso is True and rebooked.reserva is not None
    assert rebooked.reserva.codigo == "RSV-4823"
    assert rebooked.reserva.codigo != first.reserva.codigo

    apt_101_history = await repo.list_by_apartamento("101")
    assert ("RSV-4822", "cancelada") in [(r.codigo, r.status) for r in apt_101_history]


async def test_blind_availability_and_cross_apartment_cancellation_blocked(
    tmp_path: Path,
) -> None:
    db_path = tmp_path / "aurora_isolation.db"
    await seed_if_empty(db_path, DATA_DIR)
    repo = ReservasRepository(db_path)

    # RSV-4821 pertence ao apartamento 302 em 2030-03-16 (salao-de-festas)
    disp = await repo.check_disponibilidade("salao-de-festas", "2030-03-16")
    dumped = disp.model_dump()
    assert dumped == {
        "area": "salao-de-festas",
        "data": "2030-03-16",
        "disponivel": False,
    }
    assert "apartamento" not in dumped
    assert "codigo" not in dumped

    # Apartamento 101 tenta cancelar reserva RSV-4821 de 302
    attempt = await repo.cancel_reserva(codigo="RSV-4821", apartamento="101")
    assert attempt.sucesso is False
    assert attempt.reserva is None
    assert attempt.error_code == RESERVATION_NOT_FOUND

    apt_302 = await repo.list_by_apartamento("302")
    assert [(r.codigo, r.status) for r in apt_302] == [("RSV-4821", "ativa")]


async def test_concurrent_reserva_creation_allows_only_one_active_winner(
    tmp_path: Path,
) -> None:
    db_path = tmp_path / "aurora_race.db"
    await seed_if_empty(db_path, DATA_DIR)
    repo = ReservasRepository(db_path)

    # Disparo simultâneo de 101 e 202 para churrasqueira em 2030-03-30 (Garantia 5 / Passo 15)
    outcomes_pair = await asyncio.gather(
        repo.create_reserva(
            apartamento="101",
            area="churrasqueira",
            data="2030-03-30",
            taxa=80.0,
        ),
        repo.create_reserva(
            apartamento="202",
            area="churrasqueira",
            data="2030-03-30",
            taxa=80.0,
        ),
    )

    winners = [o for o in outcomes_pair if o.sucesso]
    losers = [o for o in outcomes_pair if not o.sucesso]

    assert len(winners) == 1
    assert len(losers) == 1
    assert winners[0].reserva is not None
    assert winners[0].reserva.codigo == "RSV-4822"
    assert losers[0].reserva is None
    assert losers[0].error_code == AREA_UNAVAILABLE_ON_DATE

    # Confirma que há exatamente 1 reserva ativa em 2030-03-30 somando 101 e 202
    active_101 = [
        r for r in await repo.list_by_apartamento("101", status="ativa") if r.data == "2030-03-30"
    ]
    active_202 = [
        r for r in await repo.list_by_apartamento("202", status="ativa") if r.data == "2030-03-30"
    ]
    assert len(active_101) + len(active_202) == 1

    # Disparo de alta contenção com 6 corrotinas simultâneas para outra data
    apartments = ("101", "102", "201", "202", "301", "302")
    burst_outcomes = await asyncio.gather(
        *(
            repo.create_reserva(
                apartamento=apt,
                area="salao-de-festas",
                data="2030-04-20",
                taxa=150.0,
            )
            for apt in apartments
        )
    )
    burst_winners = [o for o in burst_outcomes if o.sucesso]
    burst_losers = [o for o in burst_outcomes if not o.sucesso]
    assert len(burst_winners) == 1
    assert len(burst_losers) == 5
    assert all(loser.error_code == AREA_UNAVAILABLE_ON_DATE for loser in burst_losers)


async def test_confirmacoes_single_transition_and_cross_session_protection(
    tmp_path: Path,
) -> None:
    db_path = tmp_path / "aurora_confirmacoes.db"
    await seed_if_empty(db_path, DATA_DIR)
    repo = ConfirmacoesRepository(db_path)

    created = await repo.create_pending(
        confirmation_id="call-hitl-001",
        session_id="sess-101",
        apartamento="101",
        acao="criar_reserva",
        detalhes={"area": "salao-de-festas", "data": "2030-03-24", "taxa": 150.0},
    )
    assert created.status == "pendente"
    assert [c.to_pending_dict() for c in await repo.list_pending_by_session("sess-101")] == [
        {
            "id": "call-hitl-001",
            "acao": "criar_reserva",
            "detalhes": {"area": "salao-de-festas", "data": "2030-03-24", "taxa": 150.0},
        }
    ]

    # ID inexistente e sessão trocada não alteram nenhuma linha
    assert (
        await repo.resolve_pending(
            confirmation_id="call-inexistente",
            session_id="sess-101",
            aprovado=True,
        )
        is None
    )
    assert (
        await repo.resolve_pending(
            confirmation_id="call-hitl-001",
            session_id="sess-202",
            aprovado=False,
        )
        is None
    )

    still_pending = await repo.get_by_id("call-hitl-001")
    assert still_pending is not None and still_pending.status == "pendente"

    # Disparo concorrente de resolução sobre o mesmo ID sucede apenas uma vez
    race_resolutions = await asyncio.gather(
        repo.resolve_pending(
            confirmation_id="call-hitl-001",
            session_id="sess-101",
            aprovado=True,
        ),
        repo.resolve_pending(
            confirmation_id="call-hitl-001",
            session_id="sess-101",
            aprovado=False,
        ),
    )
    succeeded = [r for r in race_resolutions if r is not None]
    rejected = [r for r in race_resolutions if r is None]

    assert len(succeeded) == 1
    assert len(rejected) == 1
    assert succeeded[0].resolved_at is not None

    # Tentativa posterior no mesmo ID já respondido retorna None sem alterar o status gravado
    replay = await repo.resolve_pending(
        confirmation_id="call-hitl-001",
        session_id="sess-101",
        aprovado=not (succeeded[0].status == "aprovada"),
    )
    assert replay is None

    final_record = await repo.get_by_id("call-hitl-001")
    assert final_record is not None
    assert final_record.status == succeeded[0].status
    assert await repo.list_pending_by_session("sess-101") == []
