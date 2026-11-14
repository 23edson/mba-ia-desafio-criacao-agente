"""Comandos CLI `aurora-api` e `aurora-restore` gerenciados via `uv`."""

from __future__ import annotations

import asyncio
import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import uvicorn

from src.config import load_settings
from src.storage.seed import restore_initial_state


def run_api() -> None:
    """Inicia o servidor HTTP FastAPI em `http://localhost:8000` (`uv run aurora-api`)."""
    settings = load_settings()
    if settings.google_api_key:
        os.environ.setdefault("GOOGLE_API_KEY", settings.google_api_key)

    uvicorn.run(
        "src.api.app:create_app",
        factory=True,
        host=settings.aurora_host,
        port=settings.aurora_port,
    )


def run_restore(
    *,
    db_path: str | Path | None = None,
    data_dir: str | Path | None = None,
) -> None:
    """Restaura o banco SQLite ao estado inicial de `dados/` (`uv run aurora-restore`)."""
    settings = load_settings()
    resolved_db = Path(db_path) if db_path is not None else settings.resolved_db_path
    resolved_data = Path(data_dir) if data_dir is not None else settings.resolved_data_dir

    try:
        asyncio.get_running_loop()
        has_running_loop = True
    except RuntimeError:
        has_running_loop = False

    if has_running_loop:
        with ThreadPoolExecutor(max_workers=1) as pool:
            pool.submit(
                lambda: asyncio.run(restore_initial_state(resolved_db, resolved_data))
            ).result()
    else:
        asyncio.run(restore_initial_state(resolved_db, resolved_data))

    print(f"Estado inicial do Residencial Aurora restaurado em: {resolved_db}")
