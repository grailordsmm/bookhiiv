"""Typed boundary between conversion and model inference."""

from typing import Literal, Protocol

from pydantic import Field, model_validator

from ..model import Id, Record

Task = Literal["classify", "map_style", "recommend_template", "reading_order"]
ROLES = (
    "chapter_heading",
    "heading",
    "body",
    "quote",
    "verse",
    "caption",
    "note",
    "scene_break",
    "running_header",
    "footer",
)
TEMPLATES = ("classic", "modern", "elegant")


class Sample(Record):
    target: Id
    evidence: Id
    excerpt: str = Field(min_length=1, max_length=96)
    centered: bool = False
    bold: bool = False
    large: bool = False
    isolated: bool = False
    after_image: bool = False


class Request(Record):
    task: Task
    samples: list[Sample] = Field(min_length=1, max_length=6)
    styles: list[Id] = Field(default_factory=list)

    @model_validator(mode="after")
    def scope(self):
        if len({s.target for s in self.samples}) != len(self.samples):
            raise ValueError("Duplicate candidates")
        if (self.task == "map_style") != bool(self.styles):
            raise ValueError("Supply styles for style mapping only")
        return self

    @property
    def labels(self):
        return {
            "classify": ROLES,
            "map_style": self.styles,
            "recommend_template": TEMPLATES,
            "reading_order": ("position",),
        }[self.task]


class Decision(Record):
    target: Id
    label: Id
    confidence: float = Field(ge=0, le=1)
    evidence: list[Id] = Field(min_length=1)


class Response(Record):
    task: Task
    decisions: list[Decision] = Field(min_length=1, max_length=6)

    def checked(self, request):
        scope = {s.target: s.evidence for s in request.samples}
        seen = set()
        if request.task != self.task:
            raise ValueError("Wrong task")
        for d in self.decisions:
            if (
                d.target in seen
                or d.target not in scope
                or d.label not in request.labels
                or d.evidence != [scope[d.target]]
            ):
                raise ValueError("Out of scope decision")
            seen.add(d.target)
        if seen != set(scope):
            raise ValueError("Missing decisions")
        return self


class Usage(Record):
    calls: int = Field(0, ge=0)
    tokens: int = Field(0, ge=0)
    images: int = Field(0, ge=0)
    micro_usd: int = Field(0, ge=0)

    def fits(self, limit):
        return all(v <= getattr(limit, k) for k, v in self.model_dump().items())

    def plus(self, other):
        return Usage(**{k: v + getattr(other, k) for k, v in self.model_dump().items()})


class Provider(Protocol):
    version: str
    external: bool

    def estimate(self, request: Request) -> Usage: ...
    def infer(self, request: Request) -> tuple[str, Usage]: ...
