"""Testes unitários do indexador seletivo do regulamento, tool e `regulamento_agent`."""

from __future__ import annotations

import hashlib
import json

from src.agents.regulamento_agent import build_regulamento_agent
from src.config import PROJECT_ROOT
from src.regulation.indexer import RegulationIndexer
from src.tools.regulamento_tools import consultar_regulamento

REGULAMENTO_PATH = PROJECT_ROOT / "dados" / "regulamento.md"


def test_indexer_identifies_all_14_chapters_without_modifying_file() -> None:
    hash_before = hashlib.sha256(REGULAMENTO_PATH.read_bytes()).hexdigest()
    indexer = RegulationIndexer.load(REGULAMENTO_PATH)
    chapters = indexer.list_chapters()

    assert len(chapters) == 14
    assert [ch.capitulo for ch in chapters] == [
        "I",
        "II",
        "III",
        "IV",
        "V",
        "VI",
        "VII",
        "VIII",
        "IX",
        "X",
        "XI",
        "XII",
        "XIII",
        "XIV",
    ]
    assert [ch.numero for ch in chapters] == list(range(1, 15))

    summary_text = indexer.format_summary()
    for ch in chapters:
        assert f"Capítulo {ch.capitulo} ({ch.numero}): {ch.titulo}" in summary_text
    assert "**Art." not in summary_text
    assert hashlib.sha256(REGULAMENTO_PATH.read_bytes()).hexdigest() == hash_before


def test_consultar_regulamento_returns_strictly_one_chapter_for_piscina() -> None:
    indexer = RegulationIndexer.load(REGULAMENTO_PATH)

    for query in ("IV", "4", "Capítulo IV", "piscina", "horário da piscina aos domingos"):
        result = consultar_regulamento(query, indexer=indexer)
        assert result["encontrado"] is True
        assert result["capitulo"] == "IV"
        assert result["numero"] == 4
        assert result["titulo"] == "Piscina"

        conteudo = str(result["conteudo"])
        assert "**Art. 22.**" in conteudo
        assert "II. Aos domingos e feriados, a piscina funciona das 9h às 20h." in conteudo

        # Garantia 4: nenhum outro capítulo pode aparecer no retorno da tool
        assert "## Capítulo I:" not in conteudo
        assert "## Capítulo V:" not in conteudo
        assert "## Capítulo VI:" not in conteudo
        assert "## Capítulo VIII:" not in conteudo
        assert "## Capítulo IX:" not in conteudo
        assert "## Capítulo X:" not in conteudo
        assert "coleira refletiva cor de mostarda" not in conteudo
        assert "plástico bolha lilás" not in conteudo
        assert "lona xadrez vermelha" not in conteudo


def test_consultar_regulamento_other_chapters_isolated() -> None:
    indexer = RegulationIndexer.load(REGULAMENTO_PATH)

    cap_v = consultar_regulamento("V", indexer=indexer)
    assert cap_v["encontrado"] is True
    assert cap_v["capitulo"] == "V"
    assert "Academia, brinquedoteca e playground" in cap_v["titulo"]
    assert "## Capítulo IV:" not in cap_v["conteudo"]
    assert "## Capítulo VI:" not in cap_v["conteudo"]

    cap_ix = consultar_regulamento("mudanças", indexer=indexer)
    assert cap_ix["encontrado"] is True
    assert cap_ix["capitulo"] == "IX"
    assert "plástico bolha lilás" in cap_ix["conteudo"]
    assert "lona xadrez vermelha" not in cap_ix["conteudo"]


def test_consultar_regulamento_invalid_chapter_returns_only_titles_summary() -> None:
    indexer = RegulationIndexer.load(REGULAMENTO_PATH)

    for invalid_query in ("XCIX", "99", "Capítulo 99", "heliponto", "   "):
        result = consultar_regulamento(invalid_query, indexer=indexer)
        assert result["encontrado"] is False
        assert result["erro"] == "CAPITULO_NAO_ENCONTRADO"
        assert "conteudo" not in result

        disponiveis = result["capitulos_disponiveis"]
        assert len(disponiveis) == 14
        serialized = json.dumps(disponiveis, ensure_ascii=False)
        assert "Art." not in serialized
        assert "20h" not in serialized
        assert "mostarda" not in serialized


def test_regulamento_agent_uses_single_turn_mode_and_summary_only_instruction() -> None:
    indexer = RegulationIndexer.load(REGULAMENTO_PATH)
    agent = build_regulamento_agent(model="gemini-2.5-flash", indexer=indexer)

    assert agent.name == "regulamento_agent"
    assert agent.mode == "single_turn"
    assert len(agent.tools) == 1

    instruction = str(agent.instruction)
    for ch in indexer.list_chapters():
        assert ch.titulo in instruction

    # Garantia 4: instrução contém apenas o sumário de títulos, nunca os artigos do regulamento
    assert "**Art." not in instruction
    assert "Art. 22" not in instruction
    assert "20h" not in instruction
    assert "coleira refletiva cor de mostarda" not in instruction
    assert "plástico bolha lilás" not in instruction
    assert "lona xadrez vermelha" not in instruction
