"""Configurações tipadas de ambiente do Assistente Virtual do Residencial Aurora."""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv
from pydantic import BaseModel, ConfigDict, Field

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def _env_str(name: str, default: str) -> str:
    val = os.getenv(name)
    if val is None or val.strip() == "":
        return default
    return val.strip()


def _env_int(name: str, default: int) -> int:
    val = os.getenv(name)
    if val is None or val.strip() == "":
        return default
    return int(val.strip())


class Settings(BaseModel):
    """Configurações de execução carregadas a partir de variáveis de ambiente."""

    model_config = ConfigDict(extra="forbid")

    google_api_key: str = Field(default_factory=lambda: _env_str("GOOGLE_API_KEY", ""))
    gemini_model: str = Field(default_factory=lambda: _env_str("GEMINI_MODEL", "gemini-2.5-flash"))
    aurora_db_path: str = Field(
        default_factory=lambda: _env_str("AURORA_DB_PATH", "aurora_runtime.db")
    )
    aurora_data_dir: str = Field(default_factory=lambda: _env_str("AURORA_DATA_DIR", "dados"))
    aurora_host: str = Field(default_factory=lambda: _env_str("AURORA_HOST", "0.0.0.0"))
    aurora_port: int = Field(default_factory=lambda: _env_int("AURORA_PORT", 8000))

    @property
    def resolved_db_path(self) -> Path:
        path = Path(self.aurora_db_path)
        if path.is_absolute():
            return path
        return PROJECT_ROOT / path

    @property
    def resolved_data_dir(self) -> Path:
        path = Path(self.aurora_data_dir)
        if path.is_absolute():
            return path
        return PROJECT_ROOT / path


def load_settings(env_file: str | Path | None = None, *, override: bool = False) -> Settings:
    """Carrega o arquivo `.env` (quando presente) e retorna uma instância validada de `Settings`."""
    target_env = Path(env_file) if env_file is not None else PROJECT_ROOT / ".env"
    if target_env.exists():
        load_dotenv(dotenv_path=target_env, override=override)
    return Settings()
