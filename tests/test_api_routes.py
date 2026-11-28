"""Testes de integração das 6 rotas HTTP FastAPI, catálogo de erros e CLI (`SI-01.6`)."""

from __future__ import annotations

from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient

from src.api.app import create_app
from src.cli import run_restore
from src.config import PROJECT_ROOT, Settings
from tests.test_assistant_service import DeterministicAuroraLlm


def _build_test_settings(db_path: Path) -> Settings:
    return Settings(
        google_api_key="test-key",
        gemini_model="gemini-2.5-flash",
        aurora_db_path=str(db_path),
        aurora_data_dir=str(PROJECT_ROOT / "dados"),
    )


@pytest.mark.asyncio
async def test_post_sessoes_and_apartment_routes_contracts(tmp_path: Path) -> None:
    """Verifica `POST /sessoes`, `GET /apartamentos/{numero}/reservas` e `/visitantes`."""
    db_path = tmp_path / "api_contracts.db"
    app = create_app(_build_test_settings(db_path), model=DeterministicAuroraLlm())

    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
    ) as client:
        # 1. Criação de sessão válida -> 201
        res_201 = await client.post("/sessoes", json={"apartamento": "101"})
        assert res_201.status_code == 201
        body_201 = res_201.json()
        assert body_201["apartamento"] == "101"
        assert isinstance(body_201["session_id"], str) and body_201["session_id"]

        # 2. Apartamento inexistente -> 404 APARTMENT_NOT_FOUND
        res_404 = await client.post("/sessoes", json={"apartamento": "999"})
        assert res_404.status_code == 404
        assert res_404.json()["code"] == "APARTMENT_NOT_FOUND"

        # 3. Payload inválido/vazio -> 422 VALIDATION_ERROR
        res_422 = await client.post("/sessoes", json={"apartamento": "   "})
        assert res_422.status_code == 422
        assert res_422.json()["code"] == "VALIDATION_ERROR"

        # 4. GET /apartamentos/101/reservas e /visitantes -> 200 (listas JSON)
        res_reservas = await client.get("/apartamentos/101/reservas")
        assert res_reservas.status_code == 200
        assert res_reservas.json() == [
            {
                "codigo": "RSV-1377",
                "apartamento": "101",
                "area": "quadra",
                "data": "2030-03-09",
                "status": "ativa",
            }
        ]

        res_visitantes = await client.get("/apartamentos/302/visitantes")
        assert res_visitantes.status_code == 200
        assert res_visitantes.json() == [
            {
                "apartamento": "302",
                "nome": "Marina Duarte",
                "data": "2030-03-16",
            }
        ]

        # 5. GET /apartamentos/999/... -> 404 APARTMENT_NOT_FOUND
        res_apt_404 = await client.get("/apartamentos/999/reservas")
        assert res_apt_404.status_code == 404
        assert res_apt_404.json()["code"] == "APARTMENT_NOT_FOUND"

        vis_apt_404 = await client.get("/apartamentos/999/visitantes")
        assert vis_apt_404.status_code == 404
        assert vis_apt_404.json()["code"] == "APARTMENT_NOT_FOUND"

    await app.state.assistant_service.close()


@pytest.mark.asyncio
async def test_session_404_strict_bool_422_and_confirmation_409(tmp_path: Path) -> None:
    """Verifica 404 SESSION_NOT_FOUND, 422 StrictBool e 409 CONFIRMATION_CONFLICT."""
    db_path = tmp_path / "api_errors.db"
    app = create_app(_build_test_settings(db_path), model=DeterministicAuroraLlm())

    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
    ) as client:
        # 1. Sessão inexistente nas 3 rotas de sessão -> 404 SESSION_NOT_FOUND
        m_404 = await client.post(
            "/sessoes/sessao-nao-existe/mensagens",
            json={"mensagem": "Olá"},
        )
        assert m_404.status_code == 404
        assert m_404.json()["code"] == "SESSION_NOT_FOUND"

        c_404 = await client.post(
            "/sessoes/sessao-nao-existe/confirmacoes",
            json={"id": "qualquer", "aprovado": True},
        )
        assert c_404.status_code == 404
        assert c_404.json()["code"] == "SESSION_NOT_FOUND"

        e_404 = await client.get("/sessoes/sessao-nao-existe/eventos")
        assert e_404.status_code == 404
        assert e_404.json()["code"] == "SESSION_NOT_FOUND"

        # 2. Cria duas sessões válidas (101 e 202)
        s101 = (await client.post("/sessoes", json={"apartamento": "101"})).json()["session_id"]
        s202 = (await client.post("/sessoes", json={"apartamento": "202"})).json()["session_id"]

        # 3. Gera confirmação pendente em s101
        msg_res = await client.post(
            f"/sessoes/{s101}/mensagens",
            json={"mensagem": "Quero reservar o salão de festas para 2030-03-20."},
        )
        assert msg_res.status_code == 200
        msg_body = msg_res.json()
        assert len(msg_body["confirmacoes_pendentes"]) == 1
        conf_id = msg_body["confirmacoes_pendentes"][0]["id"]

        # 4. StrictBool em aprovado: rejeita strings ("sim", "true") e inteiros (1, 0) com 422
        for invalid_aprovado in ("sim", "true", 1, 0):
            bad_res = await client.post(
                f"/sessoes/{s101}/confirmacoes",
                json={"id": conf_id, "aprovado": invalid_aprovado},
            )
            assert bad_res.status_code == 422
            assert bad_res.json()["code"] == "VALIDATION_ERROR"

        # 5. ID de outra sessão (s101 usado em s202) -> 409 CONFIRMATION_CONFLICT
        cross_res = await client.post(
            f"/sessoes/{s202}/confirmacoes",
            json={"id": conf_id, "aprovado": True},
        )
        assert cross_res.status_code == 409
        assert cross_res.json()["code"] == "CONFIRMATION_CONFLICT"

        # 6. ID inexistente -> 409 CONFIRMATION_CONFLICT
        unknown_res = await client.post(
            f"/sessoes/{s101}/confirmacoes",
            json={"id": "id-inexistente", "aprovado": True},
        )
        assert unknown_res.status_code == 409
        assert unknown_res.json()["code"] == "CONFIRMATION_CONFLICT"

        # 7. Aprova em s101 -> 200
        ok_res = await client.post(
            f"/sessoes/{s101}/confirmacoes",
            json={"id": conf_id, "aprovado": True},
        )
        assert ok_res.status_code == 200
        assert ok_res.json()["confirmacoes_pendentes"] == []

        # 8. Reenvio do mesmo id já respondido -> 409 CONFIRMATION_CONFLICT
        replay_res = await client.post(
            f"/sessoes/{s101}/confirmacoes",
            json={"id": conf_id, "aprovado": True},
        )
        assert replay_res.status_code == 409
        assert replay_res.json()["code"] == "CONFIRMATION_CONFLICT"

        # 9. GET /sessoes/{session_id}/eventos -> 200 com lista cronológica sanitizada
        ev_res = await client.get(f"/sessoes/{s101}/eventos")
        assert ev_res.status_code == 200
        eventos = ev_res.json()
        assert isinstance(eventos, list)
        assert len(eventos) >= 3
        timestamps = [float(e["timestamp"]) for e in eventos]
        assert timestamps == sorted(timestamps)

    await app.state.assistant_service.close()


@pytest.mark.asyncio
async def test_cli_run_restore_resets_database_without_touching_dados(
    tmp_path: Path,
) -> None:
    """Verifica que `run_restore` restaura o banco ao estado inicial sem tocar em `dados/`."""
    db_path = tmp_path / "api_restore.db"
    data_dir = PROJECT_ROOT / "dados"
    before_snapshots = {p.name: p.read_bytes() for p in sorted(data_dir.iterdir()) if p.is_file()}

    app = create_app(_build_test_settings(db_path), model=DeterministicAuroraLlm())
    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
    ) as client:
        s101 = (await client.post("/sessoes", json={"apartamento": "101"})).json()["session_id"]
        await client.post(
            f"/sessoes/{s101}/mensagens",
            json={"mensagem": "Reserve a quadra para 2030-03-22."},
        )
        res_before = (await client.get("/apartamentos/101/reservas")).json()
        assert len(res_before) == 2

    await app.state.assistant_service.close()

    # Executa a função CLI de restauração
    run_restore(db_path=db_path, data_dir=data_dir)

    app_after = create_app(_build_test_settings(db_path), model=DeterministicAuroraLlm())
    async with AsyncClient(
        transport=ASGITransport(app=app_after),
        base_url="http://test",
    ) as client:
        res_after = (await client.get("/apartamentos/101/reservas")).json()
        assert len(res_after) == 1
        assert res_after[0]["codigo"] == "RSV-1377"

        ev_deleted = await client.get(f"/sessoes/{s101}/eventos")
        assert ev_deleted.status_code == 404

    await app_after.state.assistant_service.close()

    after_snapshots = {p.name: p.read_bytes() for p in sorted(data_dir.iterdir()) if p.is_file()}
    assert after_snapshots == before_snapshots
