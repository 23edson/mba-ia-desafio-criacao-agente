"""Indexador estrutural por capítulo de `dados/regulamento.md` para consulta sob demanda."""

from __future__ import annotations

import re
import unicodedata
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict

from src.config import PROJECT_ROOT

_CHAPTER_HEADING_RE = re.compile(
    r"^##\s+Cap[íi]tulo\s+([IVXLCDM]+)\s*[:—–-]\s*(.+?)\s*$",
    re.IGNORECASE,
)
_EXPLICIT_CHAPTER_QUERY_RE = re.compile(
    r"^(?:cap(?:[íi]tulo)?\.?\s*)?([ivxlcdm]+|\d+)$",
    re.IGNORECASE,
)

_ROMAN_TO_INT: dict[str, int] = {
    "I": 1,
    "II": 2,
    "III": 3,
    "IV": 4,
    "V": 5,
    "VI": 6,
    "VII": 7,
    "VIII": 8,
    "IX": 9,
    "X": 10,
    "XI": 11,
    "XII": 12,
    "XIII": 13,
    "XIV": 14,
}
_INT_TO_ROMAN: dict[int, str] = {num: rom for rom, num in _ROMAN_TO_INT.items()}

_CHAPTER_TOPIC_ALIASES: dict[str, tuple[str, ...]] = {
    "I": ("disposicoes gerais", "objetivo do regulamento", "aplicativo do condominio"),
    "II": (
        "direitos e deveres",
        "deveres dos moradores",
        "direitos dos moradores",
        "cota condominial",
    ),
    "III": ("silencio", "boa convivencia", "barulho", "ruido", "horario de silencio"),
    "IV": ("piscina", "horario da piscina", "exame dermatologico", "deck", "traje de banho"),
    "V": ("academia", "brinquedoteca", "playground", "aparelhos", "personal trainer"),
    "VI": (
        "salao de festas",
        "churrasqueira",
        "quadra",
        "quadra poliesportiva",
        "reservas de areas",
    ),
    "VII": (
        "portaria",
        "seguranca",
        "visitantes",
        "encomendas",
        "entregas",
        "cameras",
        "emergencia",
    ),
    "VIII": (
        "animais",
        "animais de estimacao",
        "pets",
        "caes",
        "cachorro",
        "gato",
        "coleira",
        "espaco pet",
    ),
    "IX": ("mudancas", "mudanca", "plastico bolha", "icamento"),
    "X": ("obras", "reformas", "reforma", "obra", "entulho", "lona xadrez"),
    "XI": (
        "garagem",
        "veiculos",
        "estacionamento",
        "vaga",
        "bicicletario",
        "bicicleta",
        "carregador",
    ),
    "XII": (
        "coleta de lixo",
        "lixo",
        "reciclagem",
        "coleta seletiva",
        "residuos",
        "oleo de cozinha",
    ),
    "XIII": ("infracoes", "penalidades", "multa", "multas", "advertencia", "recurso"),
    "XIV": ("disposicoes finais", "vigencia", "casos omissos"),
}


def _normalize_text(value: str) -> str:
    """Remove acentos, pontuação e normaliza espaços em minúsculas."""
    decomposed = unicodedata.normalize("NFKD", value.strip().lower())
    without_accents = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    cleaned = re.sub(r"[^a-z0-9\s]", " ", without_accents)
    return " ".join(cleaned.split())


class ChapterEntry(BaseModel):
    """Representa um único capítulo indexado de `dados/regulamento.md`."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    capitulo: str
    numero: int
    titulo: str
    cabecalho: str
    conteudo: str

    def to_summary_dict(self) -> dict[str, Any]:
        """Retorna metadados enxutos do capítulo sem o corpo dos artigos."""
        return {
            "capitulo": self.capitulo,
            "numero": self.numero,
            "titulo": self.titulo,
        }

    def to_content_dict(self) -> dict[str, Any]:
        """Retorna os dados completos de um único capítulo."""
        return {
            "capitulo": self.capitulo,
            "numero": self.numero,
            "titulo": self.titulo,
            "conteudo": self.conteudo,
        }


class RegulationIndexer:
    """Indexador em memória somente leitura dos 14 capítulos de `dados/regulamento.md`."""

    def __init__(self, *, chapters: list[ChapterEntry], source_path: Path) -> None:
        self._source_path = source_path
        self._chapters: tuple[ChapterEntry, ...] = tuple(chapters)
        self._by_roman: dict[str, ChapterEntry] = {ch.capitulo.upper(): ch for ch in self._chapters}
        self._by_number: dict[int, ChapterEntry] = {ch.numero: ch for ch in self._chapters}
        self._normalized_titles: dict[str, ChapterEntry] = {
            _normalize_text(ch.titulo): ch for ch in self._chapters
        }

    @classmethod
    def load(cls, file_path: str | Path | None = None) -> RegulationIndexer:
        """Lê `dados/regulamento.md` em modo somente leitura e separa seus capítulos."""
        resolved = (
            Path(file_path) if file_path is not None else PROJECT_ROOT / "dados" / "regulamento.md"
        )
        with resolved.open(mode="r", encoding="utf-8") as reg_file:
            raw_text = reg_file.read()

        lines = raw_text.splitlines()
        chapters: list[ChapterEntry] = []
        current_roman: str | None = None
        current_title: str | None = None
        current_header: str | None = None
        current_lines: list[str] = []

        def flush_current() -> None:
            if current_roman is None or current_title is None or current_header is None:
                return
            roman_upper = current_roman.upper()
            if roman_upper not in _ROMAN_TO_INT:
                raise ValueError(f"Numeral romano inesperado no regulamento: {roman_upper!r}")
            body = "\n".join(current_lines).strip()
            chapters.append(
                ChapterEntry(
                    capitulo=roman_upper,
                    numero=_ROMAN_TO_INT[roman_upper],
                    titulo=current_title,
                    cabecalho=current_header,
                    conteudo=body,
                )
            )

        for line in lines:
            match = _CHAPTER_HEADING_RE.match(line)
            if match is not None:
                flush_current()
                current_roman = match.group(1).upper()
                current_title = match.group(2).strip()
                current_header = line.strip().lstrip("#").strip()
                current_lines = [line.rstrip()]
            elif current_roman is not None:
                current_lines.append(line.rstrip())

        flush_current()
        return cls(chapters=chapters, source_path=resolved)

    @property
    def source_path(self) -> Path:
        return self._source_path

    def list_chapters(self) -> tuple[ChapterEntry, ...]:
        """Retorna a tupla imutável com os 14 capítulos na ordem do documento."""
        return self._chapters

    def list_summaries(self) -> list[dict[str, Any]]:
        """Retorna apenas os números e títulos dos capítulos (sem texto dos artigos)."""
        return [ch.to_summary_dict() for ch in self._chapters]

    def format_summary(self) -> str:
        """Gera lista textual enxuta dos 14 títulos de capítulos para o prompt do especialista."""
        return "\n".join(
            f"- Capítulo {ch.capitulo} ({ch.numero}): {ch.titulo}" for ch in self._chapters
        )

    def lookup(self, capitulo_or_tema: str) -> ChapterEntry | None:
        """Busca determinística que retorna estritamente 1 capítulo ou `None` se inexistente."""
        raw = capitulo_or_tema.strip()
        if not raw:
            return None

        # 1. Identificador explícito de capítulo (romano ou arábico)
        cleaned_explicit = re.sub(r"[:—–-].*$", "", raw).strip()
        explicit_match = _EXPLICIT_CHAPTER_QUERY_RE.match(cleaned_explicit)
        if explicit_match is not None:
            token = explicit_match.group(1).upper()
            if token.isdigit():
                return self._by_number.get(int(token))
            return self._by_roman.get(token)

        normalized_query = _normalize_text(raw)
        if not normalized_query:
            return None

        # Se começa explicitamente por "capitulo <token_invalido>" sem título válido, rejeita
        tokens = normalized_query.split()
        if tokens[0] in ("capitulo", "cap") and len(tokens) == 2:
            second = tokens[1].upper()
            if second.isdigit():
                return self._by_number.get(int(second))
            return self._by_roman.get(second)

        # 2. Casamento exato de título normalizado
        if normalized_query in self._normalized_titles:
            return self._normalized_titles[normalized_query]

        # 3. Casamento por alias de tema curado ou título contido
        best_chapter: ChapterEntry | None = None
        best_score = 0

        stopwords = {
            "cap",
            "capitulo",
            "sobre",
            "dos",
            "das",
            "nos",
            "nas",
            "para",
            "com",
            "que",
        }
        query_words = {w for w in tokens if len(w) >= 3 and w not in stopwords}

        for ch in self._chapters:
            norm_title = _normalize_text(ch.titulo)
            aliases = _CHAPTER_TOPIC_ALIASES.get(ch.capitulo, ())
            score = 0

            if normalized_query in norm_title or norm_title in normalized_query:
                score += 100

            for alias in aliases:
                if normalized_query == alias:
                    score += 120
                elif alias in normalized_query or normalized_query in alias:
                    score += 80

            title_words = set(norm_title.split())
            alias_words = {w for alias in aliases for w in alias.split() if len(w) >= 3}
            matched_title_words = query_words & title_words
            matched_alias_words = query_words & alias_words
            score += 30 * len(matched_title_words)
            score += 25 * len(matched_alias_words)

            if score > best_score:
                best_score = score
                best_chapter = ch

        if best_score >= 25 and best_chapter is not None:
            return best_chapter

        return None
