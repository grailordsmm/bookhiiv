"""Word confidence, corrections, and baseline isolation."""

from pathlib import Path

import pytest
from docx import Document

from backend.word import extract
from backend.word_review import confidence_counts
from backend.word_structure import prepare


def sample(tmp_path):
    source = tmp_path / "review.docx"
    d = Document()
    d.core_properties.title = "Tides"
    d.core_properties.author = "Sam"
    d.add_heading("First", 1)
    d.add_paragraph("Water rose.")
    d.add_paragraph("a quiet turn")
    d.add_paragraph("The tide turned.")
    d.add_paragraph("TWO")
    d.add_paragraph("The Return")
    d.add_paragraph("It was over.")
    d.add_table(rows=1, cols=1).cell(0, 0).text = "Fixed"
    d.save(source)
    return extract(source, language="en")


def test_confidence_and_promotion(tmp_path):
    b = sample(tmp_path)
    original = b.model_dump_json()
    rows = []
    default, _ = prepare(b, rows=rows)
    assert [r["confidence"] for r in rows[:3]] == ["high", "medium", "low"]
    assert all(r["reason"] for r in rows)
    assert sum(confidence_counts(rows).values()) == len(rows)
    assert not rows[-1]["editable"]
    assert [n.label for n in default.toc] == ["First", "TWO — The Return"]
    edited, _ = prepare(b, overrides={"b3": "chapter-title"})
    assert [n.label for n in edited.toc] == [
        "First",
        "a quiet turn",
        "TWO — The Return",
    ]
    assert edited.sections[1].blocks[1].wordRole == "opening-paragraph"
    assert [x.runs for x in b.blocks()] == [x.runs for x in edited.blocks()]
    assert b.model_dump_json() == original
    assert prepare(b)[0].model_dump() == default.model_dump()
    for change in (
        {rows[-1]["id"]: "chapter-title"},
        {"absent": "quote"},
        {"b2": "invalid"},
    ):
        with pytest.raises(ValueError):
            prepare(b, overrides=change)


def test_split_and_merge_navigation(tmp_path):
    b = sample(tmp_path)
    result, _ = prepare(b, overrides={"b6": "body-paragraph"})
    assert [n.label for n in result.toc] == ["First", "TWO"]
    result, _ = prepare(b, overrides={"b5": "body-paragraph", "b6": "subheading"})
    assert len(result.sections) == 1
    assert result.toc[0].children[0].label == "The Return"
    result, _ = prepare(b, overrides={"b2": "part-number", "b3": "part-title"})
    assert result.toc[1].label == "Water rose. — a quiet turn"
    assert result.sections[1].role == "part"


def test_binary_review():
    if not Path(".tools/poi").exists():
        pytest.skip("POI required")
    b = extract(Path("tests/fixtures/paginated.doc"), language="en")
    rows = []
    before, _ = prepare(b, rows=rows)
    target = next(r for r in rows if r["role"] == "dedication")
    after, _ = prepare(b, overrides={target["id"]: "body-paragraph"})
    assert len(after.sections) == len(before.sections) - 1
    assert target["region"] == 3
