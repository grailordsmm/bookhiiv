"""Strict Book JSON v1 for reflowable books."""

from hashlib import sha256
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

Id = Annotated[str, Field(pattern=r"^[A-Za-z][A-Za-z0-9_-]*$")]
Text = Annotated[str, Field(min_length=1)]


class Record(BaseModel):
    model_config = ConfigDict(
        extra="forbid", strict=True, allow_inf_nan=False, serialize_by_alias=True
    )


class Page(Record):
    number: int = Field(gt=0)
    widthPt: float = Field(gt=0)
    heightPt: float = Field(gt=0)


class Bounds(Record):
    page: int = Field(gt=0)
    xPt: float
    yPt: float
    widthPt: float = Field(gt=0)
    heightPt: float = Field(gt=0)


class WordSection(Record):
    start: str
    numbering: str | None = None
    restart: int | None = None
    firstPageDifferent: bool = False
    vertical: str | None = None


class WordLayout(Record):
    sections: list[WordSection]
    legacyMargins: bool = False
    headers: int = 0
    footers: int = 0
    pageFields: int = 0
    renderedBreaks: int = 0
    manualBreaks: int = 0
    breakBefore: int = 0


class WordPosition(Record):
    paragraph: int = Field(gt=0)
    section: int = Field(gt=0)
    region: int = Field(gt=0)
    boundary: Literal["manual", "section", "before"] | None = None
    contentsEntry: bool = Field(False, exclude_if=lambda value: not value)
    renderedBefore: bool = False
    blanksBefore: int = Field(0, ge=0)


class Source(Record):
    wordLayout: WordLayout | None = Field(None, exclude_if=lambda value: value is None)
    format: Literal["docx", "doc", "pdf", "epub"] = "docx"
    id: Id
    pages: list[Page] = []


class Metadata(Record):
    publisher: Text | None = None
    isbn: Text | None = None
    coverAssetId: Id | None = None
    title: Text | None
    author: Text | None
    language: str | None = Field(pattern=r"^[a-zA-Z]{2,3}(-[a-zA-Z0-9]{1,8})*$")


class Style(Record):
    fontFamily: str | None = None
    sizePt: float | None = Field(None, gt=0)
    sourceName: str = ""
    alignment: Literal["left", "right", "center", "justify"] | None = None
    leftIndentPt: float | None = Field(None, exclude_if=lambda value: value is None)
    rightIndentPt: float | None = Field(None, exclude_if=lambda value: value is None)
    color: str | None = Field(
        None, pattern=r"^#[0-9a-f]{6}$", exclude_if=lambda value: value is None
    )
    allCaps: bool | None = Field(None, exclude_if=lambda value: value is None)
    indentPt: float | None = None
    beforePt: float | None = None
    afterPt: float | None = None
    lineHeight: float | None = Field(default=None, gt=0)


class Run(Record):
    style: Id | None = None
    href: Text | None = None
    target: Id | None = None
    noteId: Id | None = None
    text: Text | None = None
    br: Literal[True] | None = Field(default=None, alias="break")
    marks: list[
        Literal[
            "bold",
            "italic",
            "underline",
            "strike",
            "superscript",
            "subscript",
            "smallCaps",
        ]
    ] = []

    @model_validator(mode="after")
    def check(self):
        if (self.text is None) == (self.br is None):
            raise ValueError("Expected text or break")
        if sum(bool(x) for x in (self.href, self.target, self.noteId)) > 1 or (
            self.href
            and not self.href.lower().startswith(("https://", "http://", "mailto:"))
        ):
            raise ValueError("Invalid link")
        return self


class Asset(Record):
    id: Id
    sourceRef: Text
    key: str = Field(pattern=r"^[a-f0-9]{64}\.(png|jpg|gif)$")
    mediaType: Literal["image/png", "image/jpeg", "image/gif"]
    decorative: bool = False
    alt: str | None = None
    width: int = Field(gt=0)
    height: int = Field(gt=0)


class Cell(Record):
    blocks: list["Block"] = Field(min_length=1)
    rowSpan: int = Field(1, gt=0)
    colSpan: int = Field(1, gt=0)
    header: bool = False


class Block(Record):
    wordPosition: WordPosition | None = Field(None, exclude_if=lambda value: value is None)
    bounds: Bounds | None = None
    id: Id
    sourceRef: Text
    type: Literal[
        "heading",
        "paragraph",
        "quote",
        "verse",
        "caption",
        "note",
        "image",
        "sceneBreak",
        "table",
        "list",
    ]
    wordRole: Literal[
        "book-title", "subtitle", "author-name", "publisher", "copyright", "dedication",
        "epigraph", "part-title", "chapter-number", "chapter-title", "chapter-subtitle",
        "section-title", "half-title", "isbn", "contents-title", "toc-entry", "foreword", "preface",
        "introduction","prologue","part-number","subheading","opening-paragraph","body-paragraph",
        "quote","dialogue","scene-break","verse","caption","list","table","footnotes","epilogue",
        "afterword","acknowledgments","about-the-author","other-books","appendix","glossary",
        "references","bibliography","endnotes","index","author-contact","author-note",
    ] | None = Field(default=None, exclude_if=lambda value: value is None)
    level: int | None = Field(None, ge=1, le=6)
    style: Id | None = None
    runs: list[Run] = []
    assetId: Id | None = None
    captionId: Id | None = None
    rows: list[list[Cell]] = []
    items: list[list["Block"]] = []
    ordered: bool | None = None
    numbering: (
        Literal["lower-alpha", "upper-alpha", "lower-roman", "upper-roman"] | None
    ) = Field(None, exclude_if=lambda value: value is None)

    @model_validator(mode="after")
    def shape(self):
        if (
            (self.type == "heading") != (self.level is not None)
            or (self.type == "table") != bool(self.rows)
            or (self.type == "list") != bool(self.items)
            or bool(self.items) != (self.ordered is not None)
            or any(not row for row in self.rows + self.items)
            or (self.type in ("image", "table", "list") and self.runs)
            or (self.type == "image" and not self.assetId)
            or (self.assetId and self.type not in ("image", "sceneBreak"))
        ):
            raise ValueError("Invalid block structure")
        return self

    def walk(self):
        yield self
        for group in self.items + [cell.blocks for row in self.rows for cell in row]:
            for child in group:
                yield from child.walk()


class Section(Record):
    id: Id
    role: Literal["front", "part", "chapter", "back"]
    sourceRef: Text
    blocks: list[Block]
    sections: list["Section"] = []

    def walk(self):
        yield self
        for child in self.sections:
            yield from child.walk()


class Node(Record):
    label: Text
    target: Id
    children: list["Node"] = []


class WarningItem(Record):
    code: Text
    sourceRef: Text
    message: Text


class FontFace(Record):
    family: Text
    weight: Literal[300, 400, 700]
    italic: bool
    key: str | None = Field(None, pattern=r"^[a-f0-9]{64}\.(ttf|otf)$")
    reason: str | None = None


class Book(Record):
    version: Literal[1] = 1
    source: Source
    metadata: Metadata
    styles: dict[Id, Style]
    sections: list[Section] = Field(min_length=1)
    assets: list[Asset] = []
    fonts: list[FontFace] = []
    toc: list[Node] = Field(min_length=1)
    warnings: list[WarningItem] = []
    # Payloads are private sidecars, never part of the serialized book.
    _files: dict[str, bytes] = {}

    @classmethod
    def restore(cls, payload, resources):
        book = cls.model_validate_json(payload)
        for asset in [*book.assets, *(f for f in book.fonts if f.key)]:
            data = resources.get(asset.key)
            if not data or sha256(data).hexdigest() != asset.key.split(".")[0]:
                raise ValueError("Missing or changed resource " + asset.key)
            book._files[asset.key] = data
        return book

    def chapters(self):
        for section in self.sections:
            yield from section.walk()

    def blocks(self):
        for section in self.chapters():
            for root in section.blocks:
                yield from root.walk()

    @model_validator(mode="after")
    def references(self):
        ids = set()
        blocks = {b.id: b.type for b in self.blocks()}
        assets = {a.id for a in self.assets}
        for obj in [*self.chapters(), *self.blocks(), *self.assets]:
            if obj.id in ids:
                raise ValueError("Duplicate ID")
            ids.add(obj.id)

        def check(key, collection):
            if key and key not in collection:
                raise ValueError(f"Missing reference {key}")

        pages = {p.number for p in self.source.pages}
        if len(pages) != len(self.source.pages):
            raise ValueError("Duplicate page number")
        check(self.metadata.coverAssetId, assets)
        for b in self.blocks():
            if b.bounds:
                check(b.bounds.page, pages)
            check(b.style, self.styles)
            check(b.assetId, assets)
            if b.captionId and blocks.get(b.captionId) != "caption":
                raise ValueError("Invalid caption")
            for r in b.runs:
                check(r.style, self.styles)
                check(r.target, blocks)
                if r.noteId and blocks.get(r.noteId) != "note":
                    raise ValueError("Invalid note")
        pending = list(self.toc)
        while pending:
            node = pending.pop()
            check(node.target, blocks)
            pending.extend(node.children)
        return self
