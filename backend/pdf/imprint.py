"""Structure publication details from recovered print rows without editing copy."""

import re

from ..model import Block, Cell, Run, Style

ISBN = re.compile(
    r"\s*(ISBN(?:-1[03])?:)?\s*([\dX-]{10,17})\s+(\[[^\]]+\])\s*", re.IGNORECASE
)


def edition_row(block):
    if len(block.runs) != 1 or not block.runs[0].text:
        return None
    match = ISBN.fullmatch(block.runs[0].text)
    if not match or len(match[2].replace("-", "")) not in (10, 13):
        return None
    return match.groups()


def editions(blocks, styles):
    first = blocks[0]
    rows = []
    for block in blocks:
        fields = edition_row(block)
        if not fields or bool(fields[0]) != (not rows):
            break
        cells = []
        for j, value in enumerate(fields):
            child = Block(
                id=f"{block.id}-field-{j}",
                type="paragraph",
                sourceRef=block.sourceRef,
                bounds=block.bounds,
                runs=[block.runs[0].model_copy(update={"text": value})]
                if value
                else [],
            )
            cells.append(Cell(blocks=[child]))
        rows.append(cells)
    styles.setdefault("editions", Style(sourceName="Publication identifiers"))
    return Block(
        id=first.id,
        type="table",
        style="editions",
        sourceRef=first.sourceRef,
        bounds=first.bounds,
        rows=rows,
    )


def structure_imprint(blocks, styles):
    result = []
    i = 0
    while i < len(blocks):
        block = blocks[i]
        fields = edition_row(block)
        if fields and fields[0]:
            table = editions(blocks[i:], styles)
            result.append(table)
            i += len(table.rows)
            continue
        i += 1
        for run in block.runs:
            if run.text:
                run.text = re.sub(
                    r"\b(www\.)\s+(?=[\w-]+\.)", r"\1", run.text, flags=re.IGNORECASE
                )
        text = "".join(r.text or "" for r in block.runs).strip()
        if re.match(r"rev\.?\s+date\b", text, re.IGNORECASE):
            styles.setdefault("revision", Style(sourceName="Revision date"))
            block.style = "revision"
        elif (
            result
            and block.type == "paragraph"
            and result[-1].type == "paragraph"
            and not fields
        ):
            prev = result[-1]
            a, b = prev.bounds, block.bounds
            gap = b.yPt - a.yPt - a.heightPt
            if (
                a.page == b.page
                and abs(a.xPt - b.xPt) < 3
                and -1 <= gap < 0.55 * b.heightPt
                and not text.lower().startswith(
                    (
                        "all rights reserved",
                        "ordering information",
                        "library of congress",
                    )
                )
            ):
                prev.runs.extend([Run(**{"break": True}), *block.runs])
                a.widthPt = max(a.widthPt, b.widthPt + b.xPt - a.xPt)
                a.heightPt = b.yPt + b.heightPt - a.yPt
                continue
        result.append(block)
    return result
