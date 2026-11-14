"""Tool de consulta seletiva sob demanda ao Regulamento Interno do Residencial Aurora."""

from __future__ import annotations

from collections.abc import Callable
from functools import lru_cache
from typing import Any

from src.regulation.indexer import RegulationIndexer


@lru_cache(maxsize=1)
def get_default_regulation_indexer() -> RegulationIndexer:
    """Retorna instância singleton em memória do indexador padrão de `dados/regulamento.md`."""
    return RegulationIndexer.load()


def consultar_regulamento(
    capitulo: str,
    *,
    indexer: RegulationIndexer | None = None,
) -> dict[str, Any]:
    """Consulta um único capítulo do Regulamento Interno pelo número romano/arábico ou tema.

    Args:
        capitulo: Número romano (ex.: 'IV'), número arábico (ex.: '4') ou tema do capítulo
            (ex.: 'piscina', 'mudanças', 'obras', 'animais', 'silêncio').

    Returns:
        Dicionário contendo `{encontrado, capitulo, numero, titulo, conteudo}` do capítulo
        único correspondente, ou `{encontrado: False, erro, capitulos_disponiveis}` com
        apenas os títulos disponíveis quando o identificador não existir.
    """
    active_indexer = indexer if indexer is not None else get_default_regulation_indexer()
    entry = active_indexer.lookup(capitulo)
    if entry is None:
        return {
            "encontrado": False,
            "erro": "CAPITULO_NAO_ENCONTRADO",
            "mensagem": f"Capítulo ou tema {capitulo!r} não encontrado no Regulamento Interno.",
            "capitulos_disponiveis": active_indexer.list_summaries(),
        }

    return {
        "encontrado": True,
        "capitulo": entry.capitulo,
        "numero": entry.numero,
        "titulo": entry.titulo,
        "conteudo": entry.conteudo,
    }


def build_consultar_regulamento_tool(
    indexer: RegulationIndexer | None = None,
) -> Callable[[str], dict[str, Any]]:
    """Cria função de tool vinculada a uma instância de `RegulationIndexer` para o ADK."""
    active_indexer = indexer if indexer is not None else get_default_regulation_indexer()

    def consultar_regulamento(capitulo: str) -> dict[str, Any]:
        """Consulta sob demanda estritamente 1 capítulo do Regulamento Interno do condomínio.

        Args:
            capitulo: Identificador do capítulo em numeral romano ('I' a 'XIV'),
                arábico ('1' a '14') ou tema (ex.: 'piscina', 'silêncio', 'mudanças', 'obras').
        """
        entry = active_indexer.lookup(capitulo)
        if entry is None:
            return {
                "encontrado": False,
                "erro": "CAPITULO_NAO_ENCONTRADO",
                "mensagem": (
                    f"Capítulo ou tema {capitulo!r} não encontrado no Regulamento Interno."
                ),
                "capitulos_disponiveis": active_indexer.list_summaries(),
            }
        return {
            "encontrado": True,
            "capitulo": entry.capitulo,
            "numero": entry.numero,
            "titulo": entry.titulo,
            "conteudo": entry.conteudo,
        }

    return consultar_regulamento
