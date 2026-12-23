"""Anonymous API for loopback development and private staging."""

import hmac
import json
import os
import re
import secrets
import time
from io import BytesIO
from pathlib import Path
from typing import Annotated, Literal
from urllib.parse import quote, urlsplit

from fastapi import FastAPI, File, Form, Request, Response, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from PIL import Image
from pydantic import BaseModel, ConfigDict, Field
from redis.exceptions import RedisError
from starlette.concurrency import run_in_threadpool

from ..jobs.store import (
    LIMIT,
    REST,
    TTL,
    Problem,
    Store,
    check,
    digest,
    iso,
    snapshot,
    token,
)
from ..workers.engine import TEMPLATE, TEMPLATES
from . import admission

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
store = Store()
COOKIE = "bh_session"
FORMATS = {
    "docx": b"PK\x03\x04",
    "doc": bytes.fromhex("d0cf11e0a1b11ae1"),
    "epub": b"PK\x03\x04",
    "pdf": b"%PDF-",
}
MIMES = {
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "doc": "application/msword",
    "epub": "application/epub+zip",
    "pdf": "application/pdf",
}
Id = Annotated[str, Field(pattern="^[a-f0-9]{48}$")]
Text = Annotated[str, Field(min_length=1, max_length=300)]


class Strict(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", str_strip_whitespace=True)


class Revision(Strict):
    revision: int = Field(ge=0)


class Job(Revision):
    id: Id


LANGUAGE = "^[a-zA-Z]{2,3}(-[a-zA-Z0-9]{1,8})*$"


class Analysis(Job):
    language: str | None = Field(None, pattern=LANGUAGE, max_length=50)


class Metadata(Strict):
    title: Text
    author: Text
    language: str = Field(pattern=LANGUAGE, max_length=50)
    isbn: Text | None = None
    publisher: Text | None = None


class Decision(Strict):
    issueId: Text
    optionId: Text


class Config(Job):
    mode: Literal["apply_template", "preserve_formatting", "preserve_layout"]
    template: Literal["classic", "modern", "elegant"] | None = None
    metadata: Metadata | None = None
    coverId: Id | None = None
    toc: Literal["auto", "preserve"] = "auto"
    autoRepair: bool = True
    outputs: list[Literal["epub"]] = Field(min_length=1, max_length=1)
    wordOverrides: dict[Text, Text] = Field(default_factory=dict, max_length=1000)
    chapters: dict[Text, bool] = Field(default_factory=dict, max_length=1000)
    removeRunning: bool = False
    decisions: list[Decision] = Field(default_factory=list, max_length=20)


class Ticket(Revision):
    kind: Literal["epub", "report"]


@app.exception_handler(Problem)
async def problem(request, exc):
    return JSONResponse(
        {"error": exc.detail},
        status_code=exc.status,
        headers={"Retry-After": "5"} if exc.status == 429 else {},
    )


@app.exception_handler(RequestValidationError)
async def invalid(request, exc):
    return await problem(
        request, Problem(422, "invalid_request", "Check the request fields.")
    )


@app.exception_handler(RedisError)
async def unavailable(request, exc):
    return await problem(
        request, Problem(503, "unavailable", "Job service unavailable.")
    )


@app.middleware("http")
async def guard(request, call_next):
    if admission.staging() and request.url.path.startswith("/api/"):
        try:
            request.state.ip = await run_in_threadpool(admission.admit, store, request)
        except Problem as exc:
            return await problem(request, exc)
        except RedisError as exc:
            return await unavailable(request, exc)
    if request.method not in ("GET", "HEAD"):
        origin = os.getenv("BOOKHIIV_ORIGIN", "https://localhost:8000")
        csrf = request.cookies.get("bh_csrf", "")
        if (
            request.headers.get("origin") != origin
            or not csrf
            or request.headers.get("x-csrf-token") != csrf
        ):
            return await problem(
                request, Problem(403, "csrf", "Invalid origin or CSRF token.")
            )
        size = request.headers.get(
            "content-length", "0" if request.method == "DELETE" else ""
        )
        maximum = (
            LIMIT
            if request.url.path == "/api/upload"
            else 10_000_000
            if request.url.path.startswith("/api/cover/")
            else 0
        )
        if (
            not size.isascii()
            or not size.isdigit()
            or len(size) > 10
            or int(size) > maximum + 65536
        ):
            return await problem(
                request, Problem(413, "size", "Body length missing or excessive.")
            )
    response = await call_next(request)
    response.headers.update(
        {
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
            "Referrer-Policy": "no-referrer",
        }
    )
    return response


def owner(req):
    return req.cookies.get(COOKIE, "")


def authorized(req, key):
    return store.authorize(key, owner(req))


def browser_admission(request, csrf):
    # Only the explicitly enabled loopback UI can substitute for local form admission.
    if admission.staging():
        return None
    secret = os.getenv("BOOKHIIV_LOCAL_TOKEN")
    origin = urlsplit(os.getenv("BOOKHIIV_ORIGIN", "https://localhost:8000"))
    if (
        secret
        and os.getenv("BOOKHIIV_LOCAL_WEB") == "1"
        and request.client
        and request.client.host in ("127.0.0.1", "::1")
        and origin.hostname in ("localhost", "127.0.0.1")
        and request.headers.get("host") == origin.netloc
        and csrf
    ):
        return hmac.digest(
            secret.encode(), ("browser:" + csrf).encode(), "sha256"
        ).hex()
    return None


@app.get("/health/live")
def live():
    return {"live": True}


@app.get("/health/ready")
def ready():
    check(
        admission.staging() and admission.ready(store), 503, "unavailable", "Not ready."
    )
    return {"ready": True}


def formats():
    return ["docx", "epub"] if admission.staging() else list(FORMATS)


@app.get("/api/capabilities")
def capabilities(request: Request, response: Response):
    csrf = request.cookies.get("bh_csrf") or token()
    response.set_cookie("bh_csrf", csrf, secure=True, httponly=True, samesite="strict")
    current = None
    key = request.cookies.get("bh_job")
    if key and owner(request):
        try:
            current = snapshot(authorized(request, key))
        except Problem:
            current = None
    return {
        "browserToken": browser_admission(request, csrf),
        "currentJob": current,
        "inputs": formats(),
        "siteKey": os.getenv("TURNSTILE_SITE_KEY") if admission.staging() else None,
        "maxBytes": LIMIT,
        "expiresIn": TTL,
        "templates": TEMPLATES,
        "externalAi": False,
        "outputs": ["epub"],
        "csrfToken": csrf,
        "admission": "turnstile" if admission.staging() else "local-only",
    }


@app.post("/api/upload", status_code=201)
def upload(
    request: Request,
    response: Response,
    file: Annotated[UploadFile, File()],
    turnstileToken: Annotated[str, Form()],
    allowExternalAi: Annotated[bool, Form()],
):
    if admission.staging():
        admission.verify(turnstileToken, request.state.ip)
    else:
        local_admission(request, turnstileToken)
    session = "bh:active:" + digest(request.cookies["bh_csrf"].encode())
    with store.lock(session):
        current = store.db.get(session)
        if current:
            existing = store.load(current.decode())
            check(
                not existing
                or existing["state"] == "expired"
                or existing["deadline"] <= time.time(),
                429,
                "session_busy",
                "Delete your current job first.",
            )
        result = save_upload(request, response, file, allowExternalAi)
        store.db.set(session, result["id"], ex=TTL)
        return result


def local_admission(request, turnstileToken):
    local = os.getenv("BOOKHIIV_LOCAL_TOKEN")
    check(
        local
        and request.client
        and request.client.host in ("127.0.0.1", "::1", "testclient")
        and (
            secrets.compare_digest(local.encode(), turnstileToken.encode())
            or secrets.compare_digest(
                (
                    browser_admission(request, request.cookies.get("bh_csrf")) or ""
                ).encode(),
                turnstileToken.encode(),
            )
            and bool(turnstileToken)
        ),
        403,
        "admission",
        "Local admission required.",
    )


def save_upload(request, response, file, allowExternalAi):
    check(not allowExternalAi, 422, "ai_disabled", "External AI is unavailable.")
    fmt = Path(file.filename or "").suffix.lower()[1:]
    check(
        fmt in formats()
        and file.content_type in (MIMES[fmt], "application/octet-stream"),
        415,
        "format",
        "Unsupported source format.",
    )
    check(file.size and file.size <= LIMIT, 413, "size", "Invalid upload size.")
    previous = request.cookies.get("bh_job", "")
    if previous and owner(request):
        j = store.load(previous)
        check(
            not j
            or j["owner"] != digest(owner(request).encode())
            or j["deadline"] <= time.time()
            or j["state"] == "expired",
            429,
            "session_busy",
            "Delete the current session before uploading again.",
        )
    key, secret = token(), token()
    with store.lock(key):
        folder = store.root / key
        folder.mkdir(mode=0o700)
        try:
            (folder / ".bookhiiv").touch()
            from hashlib import sha256

            h = sha256()
            with (folder / ("source." + fmt)).open("xb") as dest:
                size = 0
                while chunk := file.file.read(65536):
                    if not size:
                        check(
                            chunk.startswith(FORMATS[fmt]),
                            415,
                            "signature",
                            "File signature does not match.",
                        )
                    size += len(chunk)
                    check(size <= LIMIT, 413, "size", "Upload too large.")
                    h.update(chunk)
                    dest.write(chunk)
            j = store.create(key, secret, fmt, h.hexdigest())
        except Exception:
            store.purge(folder)
            raise
    for name, value in [(COOKIE, secret), ("bh_job", key)]:
        response.set_cookie(
            name,
            value,
            secure=True,
            httponly=True,
            samesite="strict",
            max_age=TTL + 600,
        )
    return snapshot(j)


def facts(j):
    check(j["baseline"] is not None)
    baseline = store.root / j["id"] / j["baseline"]
    path = baseline / "analysis.json"
    check(
        path.is_file() and digest(path.read_bytes()) == j["analysisHash"],
        409,
        "checkpoint",
        "Analysis unavailable. Upload a new source.",
    )
    info = json.loads(path.read_bytes())
    if j.get("repairReview"):
        info["warnings"] = info["warnings"] + j["warnings"]
        info["reviewItems"].append(
            {
                "issueId": "epub_review",
                "options": ["recheck"],
                "blocking": True,
                "message": "Review EPUB repair settings before resubmitting.",
            }
        )
    return info


@app.get("/api/analysis/{key}")
def analysis(request: Request, key: Id):
    with store.lock(key):
        j = authorized(request, key)
        return {
            **facts(j),
            "id": key,
            "revision": j["revision"],
            "lastConfig": j.get("config"),
        }


@app.post("/api/cover/{key}", status_code=201)
def cover(
    request: Request,
    key: Id,
    file: Annotated[UploadFile, File()],
    revision: Annotated[int, Form()],
):
    with store.lock(key):
        j = authorized(request, key)
        check(j["revision"] == revision and configurable(j))
        check(
            facts(j)["cover"]
            and file.size
            and file.size <= 10_000_000
            and len(j["covers"]) < 5,
            422,
            "cover",
            "Cover unavailable or excessive.",
        )
        try:
            with Image.open(file.file, formats=["PNG", "JPEG"]) as image:
                if image.width * image.height > 12_000_000 or getattr(
                    image, "is_animated", False
                ):
                    raise ValueError
                data = BytesIO()
                clean = image.convert("RGB")
                clean.info.clear()
                clean.save(data, "PNG")
        except (ValueError, OSError, Image.DecompressionBombError) as exc:
            raise Problem(422, "cover", "Invalid PNG or JPEG cover.") from exc
        ident = token()
        (store.root / key / ident).write_bytes(data.getvalue())
        j["covers"][ident] = digest(data.getvalue())
        store.save(j)
        return {"coverId": ident}


def configurable(j):
    return j["state"] in ("awaiting_configuration", "ready") or (
        j["state"] == "failed" and bool(j.get("adjustable"))
    )


def native(j, mode):
    """An EPUB that keeps its own package, so there are no book settings."""
    return j["format"] == "epub" and mode != TEMPLATE


def model(j, config):
    """The stored book version that a configuration converts."""
    if (config or {}).get("removeRunning"):
        return "book-trimmed.json", j.get("trimmedHash")
    return "book.json", j.get("modelHash")


def configuration(j, body):
    info = facts(j)
    decisions = {d.issueId: d.optionId for d in body.decisions}
    issues = info["reviewItems"]
    if body.wordOverrides:
        allowed = {r["id"] for r in info.get("wordReview", []) if r["editable"]}
        check(
            j["format"] in ("doc", "docx")
            and body.mode == TEMPLATE
            and all(
                k in allowed and v in info.get("wordRoles", [])
                for k, v in body.wordOverrides.items()
            ),
            422,
            "word_review",
            "Use the offered Word elements and a template.",
        )
    offered = {r["id"] for r in info.get("chapters", {}).get(body.mode, [])}
    check(
        body.chapters.keys() <= offered,
        422,
        "chapters",
        "Use the offered chapter choices.",
    )
    check(
        not body.removeRunning
        or bool(info.get("runningMatter"))
        and body.mode != "preserve_layout",
        422,
        "running_matter",
        "This file has no repeated page headers to remove.",
    )
    check(
        body.mode in info["modes"]
        and (
            body.template in info["templates"]
            if body.mode == TEMPLATE
            else body.template is None
        )
        and body.outputs == ["epub"]
        and body.toc == info["toc"]
        and (body.coverId is None or body.coverId in j["covers"])
        and (body.metadata is None) == native(j, body.mode)
        and len(decisions) == len(body.decisions) == len(issues)
        and all(decisions.get(i["issueId"]) in i["options"] for i in issues),
        422,
        "choices",
        "Use the offered settings and resolve all reviews.",
    )
    return body.model_dump()


def submit(request, key, body, action):
    idem = request.headers.get("idempotency-key", "")
    check(0 < len(idem) <= 128, 422, "idempotency", "Supply an Idempotency-Key.")
    fingerprint = digest((action + body.model_dump_json()).encode())
    with store.lock(key):
        j = authorized(request, key)
        if idem in j["keys"]:
            saved = j["keys"][idem]
            check(saved[0] == fingerprint)
            return saved[1]
        check(j["revision"] == body.revision)
        check(len(j["keys"]) < 100, 429, "attempts", "Session attempt limit reached.")
        config = None
        if action == "analyze":
            check(j["state"] == "uploaded")
            j["language"] = body.language
        elif action == "convert":
            check(configurable(j))
            config = configuration(j, body)
        else:
            check(
                j["state"] == "cancelled"
                or (j["state"] == "failed" and j["error"]["retryable"])
            )
            action = j["action"]
            config = j.get("config")
            src = store.root / key / ("source." + j["format"])
            check(
                src.exists() and digest(src.read_bytes()) == j["checksum"],
                409,
                "checkpoint",
                "Upload a new source.",
            )
        if action == "convert":
            base = store.root / key / j["baseline"]
            name, expected = model(j, config)
            if expected:
                stored = base / name
                check(
                    stored.is_file() and digest(stored.read_bytes()) == expected,
                    409,
                    "checkpoint",
                    "Baseline changed. Upload a new source.",
                )
        store.start(j, action, config)
        answer = snapshot(j)
        j["keys"][idem] = [fingerprint, answer]
        store.save(j, enqueue=True)
        return answer


@app.post("/api/analyze", status_code=202)
def analyze(request: Request, body: Analysis):
    return submit(request, body.id, body, "analyze")


@app.post("/api/convert", status_code=202)
def convert(request: Request, body: Config):
    return submit(request, body.id, body, "convert")


@app.post("/api/jobs/{key}/retry", status_code=202)
def retry(request: Request, key: Id, body: Revision):
    return submit(request, key, body, "retry")


@app.post("/api/jobs/{key}/cancel", status_code=202)
def cancel(request: Request, key: Id, body: Revision):
    with store.lock(key):
        j = authorized(request, key)
        check(j["revision"] == body.revision and j["state"] not in REST)
        store.interrupt(j, "cancelled")
        return snapshot(j)


@app.get("/api/jobs/{key}")
def status(request: Request, key: Id):
    return snapshot(authorized(request, key))


@app.get("/api/jobs/{key}/events")
def events(request: Request, key: Id):
    initial = authorized(request, key)
    cursor = request.headers.get("last-event-id", "0")
    check(
        cursor.isascii() and cursor.isdigit() and len(cursor) <= 15,
        422,
        "cursor",
        "Invalid event cursor.",
    )

    def stream():
        last = int(cursor)
        j = initial
        while True:
            for event in j["events"]:
                if event["sequence"] > last:
                    last = event["sequence"]
                    yield f"id: {last}\nevent: job\ndata: {json.dumps(event)}\n\n"
            if j["state"] in REST:
                return
            time.sleep(0.25)
            try:
                j = authorized(request, key)
            except Problem:
                return

    return StreamingResponse(
        stream(), media_type="text/event-stream", headers={"X-Accel-Buffering": "no"}
    )


@app.get("/api/preview/{key}")
def preview(
    request: Request, key: Id, revision: int | None = None, source: bool = False
):
    with store.lock(key):
        j = authorized(request, key)
        check(j["state"] == "ready" and (revision is None or revision == j["revision"]))
        if source:
            config = j.get("config") or {}
            check(
                j.get("modelHash") and not native(j, config.get("mode")),
                404,
                "source",
                "Source comparison is unavailable.",
            )
            from ..chapters import apply_outline
            from ..model import Book

            name, expected = model(j, config)
            raw = (store.root / key / j["baseline"] / name).read_bytes()
            check(digest(raw) == expected)
            book = Book.model_validate_json(raw)
            if config.get("mode") != TEMPLATE or j["format"] in ("pdf", "epub"):
                book = apply_outline(book, config.get("chapters", {}))
            report = json.loads(
                (store.root / key / j["published"] / "report.json").read_bytes()
            )
            return {
                "coverPage": bool(report.get("coverPage")),
                "sections": [
                    "\n\n".join(
                        "".join(r.text or "\n" for r in b.runs)
                        for root in sec.blocks
                        for b in root.walk()
                        if b.runs
                    )
                    for sec in book.chapters()
                ],
            }
        return Response(
            (store.root / key / j["published"] / "preview.html").read_bytes(),
            media_type="text/html",
            headers={
                "Content-Security-Policy": "sandbox; default-src 'none'; img-src data:; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'"
            },
        )


@app.post("/api/jobs/{key}/ticket")
def ticket(request: Request, key: Id, body: Ticket):
    with store.lock(key):
        j = authorized(request, key)
        check(j["state"] == "ready" and body.revision == j["revision"])
        check(
            body.kind in {a["kind"] for a in j["artifacts"]},
            422,
            "artifact",
            "Artifact unavailable.",
        )
        value = token()
        deadline = min(time.time() + 60, j["deadline"])
        j["tickets"] = {k: v for k, v in j["tickets"].items() if v[2] > time.time()}
        check(len(j["tickets"]) < 20, 429, "tickets", "Too many active tickets.")
        j["tickets"][digest(value.encode())] = [body.kind, body.revision, deadline]
        store.save(j)
        return {"token": value, "expiresAt": iso(deadline)}


def saved_name(j, name):
    """Name the EPUB after the book, without characters that file systems reject."""
    title = ((j.get("config") or {}).get("metadata") or {}).get("title") or ""
    title = re.sub(r'[<>:"/\\|?*\x00-\x1f\x7f]+', " ", title)
    title = " ".join(title.split()).strip(". ")[:100].strip(". ")
    if not title or name != "book.epub":
        return name
    if re.fullmatch(r"(?:con|prn|aux|nul|com\d|lpt\d)", title, re.IGNORECASE):
        title += " book"
    return title + ".epub"


@app.get("/api/download/{key}")
def download(request: Request, key: Id, kind: Literal["epub", "report"]):
    with store.lock(key):
        j = authorized(request, key)
        auth = request.headers.get("authorization", "")
        value = (
            j["tickets"].get(digest(auth[7:].encode()))
            if auth.startswith("Bearer ")
            else None
        )
        check(
            j["state"] == "ready"
            and value
            and value[:2] == [kind, j["revision"]]
            and value[2] > time.time(),
            404,
            "ticket",
            "Artifact not found.",
        )
        name, mime = (
            ("book.epub", "application/epub+zip")
            if kind == "epub"
            else ("report.json", "application/json")
        )
        return Response(
            (store.root / key / j["published"] / name).read_bytes(),
            media_type=mime,
            headers={
                "Content-Disposition": f'attachment; filename="{name}"; '
                f"filename*=UTF-8''{quote(saved_name(j, name))}"
            },
        )


@app.delete("/api/session/{key}", status_code=204)
def delete(request: Request, key: Id):
    with store.lock(key):
        j = store.load(key)
        check(
            j and j["owner"] == digest(owner(request).encode()),
            404,
            "not_found",
            "Job not found.",
        )
        if j["state"] != "expired":
            store.interrupt(j, "expired")
    return Response(status_code=204)


# Static export only. No access to source files or private job storage.
if not admission.staging() and os.getenv("BOOKHIIV_LOCAL_WEB") == "1":

    @app.get("/favicon.ico", include_in_schema=False)
    def no_favicon():
        return Response(status_code=204)

    app.mount(
        "/",
        StaticFiles(
            directory=Path(__file__).resolve().parents[2] / "apps/web/out", html=True
        ),
        name="web",
    )
