"""Synthetic English Word calibration and held-out evaluation. No network."""

import json
from pathlib import Path

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Pt

from backend.ai.contracts import Usage
from backend.ai.engine import analyze
from backend.ai.local import Local
from backend.ai.session import Session
from backend.epub import convert
from backend.word import extract

CALIBRATION = [
    "VIII",
    "XIII",
    "EIGHT",
    "FOUR",
    "25",
    "Part Seven",
    "The Garden",
    "MIDNIGHT",
    "Wait!",
    "Before sunrise.",
    "A Small Note",
    "KEEP OUT",
]
EVALUATION = [
    "IX",
    "XIV",
    "SIXTEEN",
    "THREE",
    "38",
    "Part Nine",
    "The Harbor",
    "AFTERNOON",
    "Stop!",
    "Until tomorrow.",
    "The Little House",
    "DO NOT ENTER",
]


def fixture(path, markers):
    d = Document()
    d.core_properties.title = "A Season at Sea"
    d.core_properties.author = "BookHiiv Samples"
    for n, marker in enumerate(markers):
        p = d.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.paragraph_format.space_before = Pt(20)
        p.add_run(marker).bold = n % 2 == 1
        d.add_paragraph(
            "A gull settled on the railing, its feathers still wet from the morning rain."
        )
    d.save(path)
    return extract(path, language="en")


def assess(book):
    job = Session(Local(), Usage(calls=12, tokens=4096))
    result, report = analyze(book, job, apply=True)
    expected = {f"b{i * 2 + 1}" for i in range(6)}

    def score(b):
        detected = {x.id for x in b.blocks() if x.level == 1}
        return {
            "correct": len(detected & expected),
            "missed": len(expected - detected),
            "falsePositives": len(detected - expected),
        }

    return result, {
        "baseline": score(book),
        "assisted": score(result),
        "analysis": report,
    }


def main():
    out = Path("out/ai-proof")
    out.mkdir(exist_ok=True, parents=True)
    reports = {}
    for name, markers in [("calibration", CALIBRATION), ("evaluation", EVALUATION)]:
        original = fixture(out / (name + ".docx"), markers)
        result, report = assess(original)
        reports[name] = report
        if name == "evaluation":
            from tempfile import TemporaryDirectory

            with TemporaryDirectory() as temp:
                path = Path(temp) / "assisted.epub"
                report["validation"] = convert(result, "classic", path)
                (out / "assisted.epub").write_bytes(path.read_bytes())
        print(name, report["baseline"], report["assisted"])
    (out / "results.json").write_text(json.dumps(reports, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
