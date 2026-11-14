"""Catálogo imutável em memória carregado em modo somente leitura de `dados/`."""

from __future__ import annotations

import json
import unicodedata
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

from src.config import PROJECT_ROOT


def _normalize_slug(value: str) -> str:
    """Normaliza acentos, espaços e caixa para comparação tolerante de identificadores."""
    normalized = unicodedata.normalize("NFKD", value.strip().lower())
    ascii_only = "".join(ch for ch in normalized if not unicodedata.combining(ch))
    collapsed = "-".join(ascii_only.replace("_", " ").replace("-", " ").split())
    return collapsed


class ApartamentoInfo(BaseModel):
    """Metadados imutáveis de um apartamento do Residencial Aurora."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    numero: str = Field(min_length=1)
    morador: str = Field(min_length=1)


class AreaInfo(BaseModel):
    """Metadados imutáveis de uma área comum reservável."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    id: str = Field(min_length=1)
    nome: str = Field(min_length=1)
    taxa: float = Field(ge=0.0)

    @property
    def requires_confirmation(self) -> bool:
        """Indica se reservas desta área geram cobrança e exigem confirmação HITL."""
        return self.taxa > 0.0


class Catalog:
    """Leitor estritamente somente leitura para `apartamentos.json` e `areas.json`."""

    def __init__(
        self,
        *,
        apartments: list[ApartamentoInfo],
        areas: list[AreaInfo],
        data_dir: Path,
    ) -> None:
        self._data_dir = data_dir
        self._apartments_by_num: dict[str, ApartamentoInfo] = {
            apt.numero: apt for apt in apartments
        }
        self._areas_by_id: dict[str, AreaInfo] = {area.id: area for area in areas}
        self._areas_by_alias: dict[str, AreaInfo] = {}
        for area in areas:
            self._areas_by_alias[_normalize_slug(area.id)] = area
            self._areas_by_alias[_normalize_slug(area.nome)] = area
            # Alias curto usual (ex.: "quadra" -> "quadra", "salao" -> "salao-de-festas")
            first_token = _normalize_slug(area.nome).split("-")[0]
            if first_token and first_token not in self._areas_by_alias:
                self._areas_by_alias[first_token] = area

    @classmethod
    def load(cls, data_dir: str | Path | None = None) -> Catalog:
        """Carrega `apartamentos.json` e `areas.json` em modo estritamente somente leitura."""
        resolved_dir = Path(data_dir) if data_dir is not None else PROJECT_ROOT / "dados"
        apartments_path = resolved_dir / "apartamentos.json"
        areas_path = resolved_dir / "areas.json"

        with apartments_path.open(mode="r", encoding="utf-8") as apt_file:
            raw_apartments = json.load(apt_file)

        with areas_path.open(mode="r", encoding="utf-8") as areas_file:
            raw_areas = json.load(areas_file)

        apartments = [ApartamentoInfo.model_validate(item) for item in raw_apartments]
        areas = [AreaInfo.model_validate(item) for item in raw_areas]
        return cls(apartments=apartments, areas=areas, data_dir=resolved_dir)

    @property
    def data_dir(self) -> Path:
        """Diretório `dados/` de origem (somente leitura)."""
        return self._data_dir

    def apartment_exists(self, numero: str) -> bool:
        """Verifica se o número de apartamento existe no catálogo oficial."""
        return numero.strip() in self._apartments_by_num

    def get_apartment(self, numero: str) -> ApartamentoInfo | None:
        """Retorna os metadados do apartamento ou `None` se inexistente."""
        return self._apartments_by_num.get(numero.strip())

    def list_apartments(self) -> tuple[ApartamentoInfo, ...]:
        """Retorna todos os apartamentos cadastrados em ordem de carga."""
        return tuple(self._apartments_by_num.values())

    def list_apartment_numbers(self) -> tuple[str, ...]:
        """Retorna todos os números de apartamentos válidos."""
        return tuple(self._apartments_by_num.keys())

    def other_apartments(self, current_numero: str) -> tuple[ApartamentoInfo, ...]:
        """Retorna os apartamentos distintos de `current_numero`."""
        normalized = current_numero.strip()
        return tuple(apt for num, apt in self._apartments_by_num.items() if num != normalized)

    def area_exists(self, area_id: str) -> bool:
        """Verifica se `area_id` corresponde exatamente a um `id` oficial de área."""
        return area_id.strip() in self._areas_by_id

    def get_area(self, area_id: str) -> AreaInfo | None:
        """Busca uma área pelo seu `id` canônico (`salao-de-festas`, `churrasqueira`, `quadra`)."""
        return self._areas_by_id.get(area_id.strip())

    def resolve_area(self, area_ref: str) -> AreaInfo | None:
        """Resolve uma área por `id` canônico ou nome/alias normalizado."""
        exact = self._areas_by_id.get(area_ref.strip())
        if exact is not None:
            return exact
        return self._areas_by_alias.get(_normalize_slug(area_ref))

    def list_areas(self) -> tuple[AreaInfo, ...]:
        """Retorna todas as áreas comuns cadastradas."""
        return tuple(self._areas_by_id.values())
