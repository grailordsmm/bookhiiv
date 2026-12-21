import argparse
import json
import subprocess
from pathlib import Path
from zipfile import BadZipFile

from lxml.etree import XMLSyntaxError

from .ai.contracts import Usage
from .ai.engine import analyze
from .ai.local import Local
from .ai.session import Session, external_session
from .epub import MODES, convert
from .quality import ReviewRequired, qualify
from .word import extract


def main():
    p = argparse.ArgumentParser(
        description="Convert local IDML, PDF or Word files or validate and safely repair an EPUB copy"
    )
    p.add_argument("source", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument(
        "--kfx",
        type=Path,
        help="Also attempt a local KFX copy of eligible Classic English prose. EPUB remains available on failure.",
    )
    p.add_argument("--design", choices=MODES)
    p.add_argument(
        "--layout", choices=("reflowable", "fixed"), help="Required for PDF input"
    )
    p.add_argument(
        "--remove-running-matter",
        action="store_true",
        help="Remove recurring PDF margin text and folios after review",
    )
    p.add_argument("--language")
    for field in ["title", "author", "publisher", "isbn", "cover"]:
        p.add_argument("--" + field)
    p.add_argument("--no-repair", action="store_true")
    p.add_argument(
        "--ai",
        choices=("off", "local", "openai"),
        default="off",
        help="Optional Word analysis. OpenAI sends selected excerpts and formatting flags externally.",
    )
    p.add_argument(
        "--allow-external-ai",
        action="store_true",
        help="Consent to sending short ambiguous excerpts and style flags to OpenAI for this job",
    )
    p.add_argument(
        "--apply-headings",
        action="store_true",
        help="Use only corroborated high-confidence local chapter markers",
    )
    a = p.parse_args()
    if a.source.suffix.lower() == ".indd":
        from .idml import INDD_MESSAGE

        p.error(INDD_MESSAGE)
    is_idml = a.source.suffix.lower() == ".idml"
    if is_idml and (a.layout == "fixed" or a.remove_running_matter):
        p.error("IDML supports reflow only. Export fixed EPUB from InDesign.")
    is_pdf = a.source.suffix.lower() == ".pdf"
    if not (is_idml or is_pdf) and (a.layout or a.remove_running_matter):
        p.error("PDF layout options require a PDF source")
    if a.apply_headings and a.ai != "local":
        p.error("--apply-headings requires --ai local")
    if a.allow_external_ai and a.ai != "openai":
        p.error("External consent applies only to --ai openai")
    if a.output.exists():
        p.error("Output already exists")
    try:
        if is_idml:
            from .idml import extract_idml

            if (
                not all((a.design, a.language, a.title, a.author))
                or a.ai != "off"
                or a.cover
            ):
                p.error(
                    "Local IDML requires --design, --language, --title and --author without AI or cover overrides"
                )
            book, stats = extract_idml(
                a.source,
                language=a.language,
                title=a.title,
                author=a.author,
                publisher=a.publisher,
                isbn=a.isbn,
            )
            result = convert(book, a.design, a.output, auto=not a.no_repair)
            result.update(layout="reflowable", analysis=stats)
        elif is_pdf:
            if not a.layout or not a.language:
                p.error("PDF requires --layout and --language")
            if a.ai != "off" or a.cover:
                p.error(
                    "PDF uses local processing and does not support AI or cover overrides"
                )
            options = {
                "language": a.language,
                "title": a.title,
                "author": a.author,
                "publisher": a.publisher,
                "isbn": a.isbn,
            }
            if a.layout == "fixed":
                if a.design or a.remove_running_matter:
                    p.error(
                        "Fixed layout retains whole pages without templates or margin removal"
                    )
                from .pdf.fixed import fixed

                result = fixed(a.source, a.output, auto=not a.no_repair, **options)
            else:
                if not a.design:
                    p.error("Reflowable PDF requires --design")
                from .pdf.reflow import extract_pdf

                book, stats = extract_pdf(
                    a.source, remove_running=a.remove_running_matter, **options
                )
                result = convert(book, a.design, a.output, auto=not a.no_repair)
                result.update(layout=a.layout, analysis=stats)
        elif a.source.suffix.lower() == ".epub":
            if a.ai != "off":
                p.error(
                    "Native EPUB validation and repair use deterministic checks only"
                )
            if any(
                [a.design, a.language, a.title, a.author, a.publisher, a.isbn, a.cover]
            ):
                p.error("Native repair retains existing metadata and design")
            result = qualify(a.source, a.output, auto=not a.no_repair)
        else:
            if not a.design or not a.language:
                p.error("Word input requires --design and --language")
            book = extract(
                a.source,
                language=a.language,
                title=a.title,
                author=a.author,
                publisher=a.publisher,
                isbn=a.isbn,
                cover=a.cover,
            )
            session = None
            if a.ai == "local":
                session = Session(Local(), Usage(calls=12, tokens=4096))
            elif a.ai == "openai":
                session = external_session(a.allow_external_ai)
            book, analysis = analyze(book, session, apply=a.apply_headings)
            result = convert(book, a.design, a.output, auto=not a.no_repair)
            result["analysis"] = analysis
            result["recommendation"] = analysis["template"]
        if a.kfx:
            from .kfx import add_kfx

            add_kfx(a.output, a.kfx, result)
        print(json.dumps(result, indent=2))
    except ReviewRequired as exc:
        print(json.dumps(exc.report, indent=2))
        p.error(str(exc))
    except (
        OSError,
        ValueError,
        KeyError,
        IndexError,
        BadZipFile,
        XMLSyntaxError,
        subprocess.TimeoutExpired,
    ) as exc:
        p.error(str(exc))


if __name__ == "__main__":
    main()
