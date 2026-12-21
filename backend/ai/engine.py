"""Word-only interpretation. Never modify source text or reorder blocks."""

import re
from collections import Counter

from ..epub import recommend
from ..model import Book, Node, Section
from .contracts import Request, Sample
from .local import Local
from .session import Session

THRESHOLD = 0.94
MARKER = re.compile(
    r"(?:part\s+)?(?:[ivxlcdm]+|\d{1,3}|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|fourteen|fifteen|sixteen|seventeen|eighteen|nineteen|twenty)|prologue|epilogue",
    re.IGNORECASE,
)


def text(b):
    return "".join(r.text or "\n" for r in b.runs)


def candidates(book):
    for section in book.chapters():
        for i, b in enumerate(section.blocks):
            if b.type != "paragraph" or not b.style or not b.runs:
                continue
            if any(r.href or r.target or r.noteId for r in b.runs):
                continue
            value = text(b).strip()
            if not value or len(value) > 96:
                continue
            style = book.styles[b.style]
            centered = style.alignment == "center"
            bold = all("bold" in r.marks for r in b.runs if r.text)
            large = any(
                (book.styles[k].sizePt or 0) >= 15
                for k in [b.style, *(r.style for r in b.runs if r.style)]
            )
            previous = section.blocks[i - 1] if i else None
            after_image = previous is not None and previous.type == "image"
            isolated = (
                previous is None
                or not text(previous).strip()
                or (style.beforePt or 0) >= 12
            )
            if not (
                after_image
                or value.count("\n") >= 2
                or (
                    len(value) <= 64
                    and (centered or bold or large or MARKER.fullmatch(value))
                )
            ):
                continue
            yield Sample(
                target=b.id,
                evidence=b.style,
                excerpt=value,
                centered=centered,
                bold=bold,
                large=large,
                isolated=isolated,
                after_image=after_image,
            )


def promote(book, targets):
    """Split the sole unstructured Word section, retaining the original block sequence."""
    result = book.model_copy(deep=True)
    section = result.sections[0]
    result.sections = []
    result.toc = []
    for b in section.blocks:
        if b.id in targets:
            b.type = "heading"
            b.level = 1
        if not result.sections or b.id in targets:
            chapter = Section(
                id=f"c{len(result.sections) + 1}",
                role="chapter" if b.id in targets else "front",
                sourceRef=b.sourceRef,
                blocks=[],
            )
            result.sections.append(chapter)
            result.toc.append(
                Node(
                    label=text(b).strip()
                    if b.id in targets
                    else book.metadata.title or "Front matter",
                    target=b.id,
                )
            )
        result.sections[-1].blocks.append(b)
    restored = Book.restore(result.model_dump_json(), book._files)
    if [(b.id, b.runs) for b in book.blocks()] != [
        (b.id, b.runs) for b in restored.blocks()
    ]:
        raise ValueError("Interpretation changed manuscript content")
    return restored


def analyze(book: Book, session: Session | None = None, *, apply=False):
    samples = list(candidates(book))
    blocks = list(book.blocks())
    structured = any(b.type == "heading" for b in blocks)
    document = (
        "partially_formatted"
        if samples
        and (structured or any(s.centered or s.bold or s.large for s in samples))
        else "formatted"
        if structured
        else "raw"
    )
    report = {
        "document": document,
        "template": recommend(book),
        "provider": session.provider.version if session else "off",
        "candidates": len(samples),
        "decisions": [],
        "applied": [],
        "review": [],
        "usage": session.used.model_dump()
        if session
        else {"calls": 0, "tokens": 0, "images": 0, "micro_usd": 0},
    }
    if not session or not samples:
        report["status"] = "disabled" if not session else "clear_structure"
        return book, report
    local = isinstance(session.provider, Local)
    if local and (book.metadata.language or "").split("-")[0].lower() != "en":
        report.update(status="unsupported_language", review=[s.target for s in samples])
        return book, report
    # One representative per identical excerpt and layout. Keep source IDs local.
    groups = {}
    remaining = sum(len(text(b)) for b in blocks) // 4
    for s in samples:
        key = (s.excerpt, s.centered, s.bold, s.large, s.isolated, s.after_image)
        if key not in groups and session.provider.external:
            if len(s.excerpt) > remaining:
                report["review"].append(s.target)
                continue
            remaining -= len(s.excerpt)
        groups.setdefault(key, []).append(s)
    batches = list(groups.values())
    eligible = set()
    repetitions = Counter(s.excerpt.casefold() for s in samples)
    chosen = Counter()
    for start in range(0, len(batches), 6):
        batch = batches[start : start + 6]
        answer = session.ask(
            Request(task="classify", samples=[group[0] for group in batch])
        )
        if not answer:
            report["review"].extend(
                s.target for group in batches[start:] for s in group
            )
            break
        by_id = {d.target: d for d in answer.decisions}
        for group in batch:
            d = by_id[group[0].target]
            for sample in group:
                # Only locally calibrated, corroborated headings may change structure.
                safe = bool(
                    local
                    and d.label == "chapter_heading"
                    and d.confidence >= THRESHOLD
                    and MARKER.fullmatch(sample.excerpt)
                    and repetitions[sample.excerpt.casefold()] == 1
                    and sample.isolated
                    and not sample.after_image
                    and (sample.centered or sample.large or sample.bold)
                    and not structured
                    and len(book.sections) == 1
                    and not book.sections[0].sections
                )
                if safe:
                    eligible.add(sample.target)
                if not (safe and apply):
                    report["review"].append(sample.target)
                chosen[d.label] += 1
                mapped = {
                    "chapter_heading": "heading",
                    "body": "paragraph",
                    "scene_break": "sceneBreak",
                }.get(d.label, d.label)
                style = (
                    next(
                        (
                            b.style
                            for b in blocks
                            if b.type == mapped and b.style and b.id != sample.target
                        ),
                        None,
                    )
                    if mapped != "paragraph"
                    else None
                )
                report["decisions"].append(
                    {
                        "target": sample.target,
                        "evidence": [sample.evidence],
                        "label": d.label,
                        "confidence": d.confidence,
                        "eligible": safe,
                        "suggestedStyle": style,
                    }
                )
    if chosen["verse"] >= 2 and not session.stopped:
        report["template"] = "elegant"
    report.update(
        status=session.stopped or ("review" if report["review"] else "applied"),
        usage=session.used.model_dump(),
        cacheHits=session.hits,
    )
    if apply and eligible and not session.stopped:
        report["applied"] = [b.id for b in blocks if b.id in eligible]
        return promote(book, eligible), report
    if session.stopped:
        report["review"] = [s.target for s in samples]
    return book, report
