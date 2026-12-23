"""End-to-end local service checks using a private, disposable Redis process."""

import json
import os
import shutil
import socket
import subprocess
import sys
import time
from io import BytesIO
from zipfile import ZipFile

import pytest
from docx import Document
from fastapi.testclient import TestClient
from PIL import Image
from redis import Redis
from redis.exceptions import RedisError
from rq import SimpleWorker
from rq.serializers import JSONSerializer

from backend.api import main
from backend.jobs.store import Store, digest
from backend.workers.runner import execute

ORIGIN = "https://localhost:8000"
META = {"title": "Tide", "author": "Lee", "language": "en"}


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    exe = os.getenv("BOOKHIIV_TEST_REDIS") or shutil.which("redis-server")
    if not exe:
        pytest.skip("Set BOOKHIIV_TEST_REDIS to the Redis server executable")
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    temp = tmp_path_factory.mktemp("redis")
    url = f"redis://127.0.0.1:{port}/0"
    proc = subprocess.Popen(
        [
            exe,
            "--bind",
            "127.0.0.1",
            "--port",
            str(port),
            "--save",
            "",
            "--appendonly",
            "no",
        ],
        cwd=temp,
        stdout=subprocess.DEVNULL,
    )
    try:
        for _ in range(50):
            if proc.poll() is not None:
                pytest.fail("Redis startup failed")
            try:
                Redis.from_url(url).ping()
                break
            except RedisError:
                time.sleep(0.1)
        yield url
    finally:
        proc.terminate()
        proc.wait(timeout=5)


@pytest.fixture
def client(tmp_path, server, monkeypatch):
    monkeypatch.setenv("BOOKHIIV_REDIS", server)
    monkeypatch.setenv("BOOKHIIV_STORAGE", str(tmp_path / "jobs"))
    monkeypatch.setenv("BOOKHIIV_LOCAL_TOKEN", "local-test")
    monkeypatch.setenv("BOOKHIIV_ORIGIN", ORIGIN)
    monkeypatch.setattr(main, "store", Store())

    with TestClient(main.app, base_url=ORIGIN) as c:
        c.headers.update(
            {
                "Origin": ORIGIN,
                "X-CSRF-Token": c.get("/api/capabilities").json()["csrfToken"],
            }
        )
        yield c


def prose(path):
    from backend.word import extract

    book = Document()
    for title, line in [
        ("Chapter 1", "Mara watched the tide."),
        ("Chapter 2", "The light came on at dusk."),
    ]:
        book.add_heading(title, level=1)
        book.add_paragraph(line)
        book.add_paragraph("Hold fast.").runs[0].italic = True
    book.save(path)
    return extract(
        path,
        language="en",
        title="The Lantern",
        author="Lee Park",
        publisher="Harbour Press",
    )


def manuscript():
    doc = Document()
    doc.add_heading("Chapter 1", level=1)
    doc.add_paragraph("The tide turned.")
    buf = BytesIO()
    doc.save(buf)
    return buf.getvalue()


def upload(c, raw=None, fmt="docx"):
    r = c.post(
        "/api/upload",
        data={"turnstileToken": "local-test", "allowExternalAi": "false"},
        files={"file": ("private." + fmt, raw or manuscript(), main.MIMES[fmt])},
    )
    assert r.status_code == 201, r.text
    return r.json()["id"]


def post(c, url, data, idem="first", status=202):
    r = c.post("/api/" + url, json=data, headers={"Idempotency-Key": idem})
    assert r.status_code == status, r.text
    return r.json()


def run(heavy=False):
    store = main.store
    worker = SimpleWorker(
        [store.queue(heavy)], connection=store.db, serializer=JSONSerializer
    )
    assert worker.work(burst=True, logging_level="ERROR")


def config(key, rev=0):
    return {
        "id": key,
        "revision": rev,
        "mode": "apply_template",
        "template": "classic",
        "metadata": META,
        "outputs": ["epub"],
    }


def state(c, key):
    return c.get("/api/jobs/" + key).json()


@pytest.mark.skipif(not os.getenv("EPUBCHECK_JAR"), reason="EPUBCheck required")
def test_journey(client):
    c = client
    key = upload(c)
    job = "jobs/" + key
    start = {"id": key, "revision": 0}
    first = post(c, "analyze", start)
    assert first == post(c, "analyze", start)
    post(c, "analyze", dict(start, revision=1), status=409)
    assert main.store.queue(False).count == 1
    run()
    assert state(c, key)["state"] == "awaiting_configuration", state(c, key)
    info = c.get("/api/analysis/" + key).json()
    assert info["counts"]["blocks"] == 2
    assert info["confidenceCounts"] == {"high": 1, "medium": 1}
    assert info["wordReview"][0]["confidence"] == "high"
    assert info["wordReview"][1]["excerpt"] == "The tide turned."
    for n, change in enumerate(
        (
            {"wordOverrides": {"missing": "body-paragraph"}},
            {"wordOverrides": {"b2": "unknown-role"}},
            {
                "wordOverrides": {"b2": "quote"},
                "mode": "preserve_formatting",
                "template": None,
            },
        )
    ):
        post(c, "convert", dict(config(key), **change), f"bad-review-{n}", 422)
    cfg = config(key)
    assert c.get("/api/capabilities").json()["outputs"] == ["epub"]
    post(c, "convert", dict(cfg, outputs=["kfx"]), "bad", 422)
    buf = BytesIO()
    Image.new("RGB", (120, 160), "red").save(buf, "PNG")
    r = c.post(
        "/api/cover/" + key,
        files={"file": ("image.png", buf.getvalue(), "image/png")},
        data={"revision": 0},
    )
    assert r.status_code == 201, r.text
    cfg.update(coverId=r.json()["coverId"], wordOverrides={"b2": "quote"})
    post(c, "convert", cfg, "build")
    run()
    ready = state(c, key)
    assert ready["state"] == "ready", ready
    assert ready["revision"] == 1 and ready["expiresAt"] == first["expiresAt"]
    preview = c.get("/api/preview/" + key)
    assert (
        "The tide turned." in preview.text
        and "sandbox" in preview.headers["content-security-policy"]
    )
    events = c.get("/api/" + job + "/events", headers={"Last-Event-ID": "2"})
    snapshots = [
        json.loads(line[6:])
        for line in events.text.splitlines()
        if line.startswith("data: ")
    ]
    assert [s["sequence"] for s in snapshots] == list(range(3, ready["sequence"] + 1))
    assert [s["state"] for s in snapshots] == [
        "extracting",
        "analyzing",
        "awaiting_configuration",
        "formatting",
        "generating",
        "validating_epub",
        "quality_checking",
        "ready",
    ]

    def download(kind):
        ticket = post(c, job + "/ticket", {"revision": 1, "kind": kind}, status=200)
        headers = {"Authorization": "Bearer " + ticket["token"]}
        url = "/api/download/" + key + "?kind=" + kind
        assert c.get(url).status_code == 404
        res = c.get(url, headers=headers)
        assert res.status_code == 200 and "no-store" in res.headers["cache-control"]
        return res.content, headers

    data, auth = download("epub")
    with ZipFile(BytesIO(data)) as z:
        assert "EPUB/cover.xhtml" in z.namelist()
    source = c.get("/api/preview/" + key + "?source=true").json()
    assert source["coverPage"] is True
    report, _ = download("report")
    assert json.loads(report)["sha256"] == digest(data)
    assert json.loads(report)["wordOverrides"] == {"b2": "quote"}
    assert json.loads(report)["elementCounts"]["quote"] == 1
    assert b"The tide turned." not in report
    assert c.get("/api/analysis/" + key).json()["lastConfig"]["wordOverrides"] == {
        "b2": "quote"
    }
    url = "/api/download/" + key + "?kind=epub"
    with TestClient(main.app, base_url=ORIGIN) as other:
        assert other.get(url, headers=auth).status_code == 404
        assert other.get("/api/jobs/" + key).status_code == 404
    baseline = main.store.load(key)["baseline"]
    post(c, "convert", cfg, "stale", 409)
    post(c, "convert", dict(cfg, revision=1, template="modern"), "adjust")
    assert c.get(url, headers=auth).status_code == 404
    assert c.get("/api/preview/" + key).status_code == 409
    run()
    assert state(c, key)["state"] == "ready" and state(c, key)["revision"] == 2
    assert main.store.load(key)["baseline"] == baseline
    assert c.get(url, headers=auth).status_code == 404
    for _ in range(2):
        assert c.delete("/api/session/" + key).status_code == 204
    assert not (main.store.root / key).exists()
    assert c.get("/api/jobs/" + key).status_code == 410


def test_unsupported_manuscripts(client):
    assert set(client.get("/api/capabilities").json()["inputs"]) == {
        "doc",
        "docx",
        "pdf",
        "epub",
    }
    for name, mime in (
        ("book.idml", "application/vnd.adobe.indesign-idml-package"),
        ("book.indd", "application/octet-stream"),
    ):
        response = client.post(
            "/api/upload",
            files={"file": (name, b"PK\x03\x04sample", mime)},
            data={"turnstileToken": "local-test", "allowExternalAi": "false"},
        )
        assert response.status_code == 415


def test_admission_and_cancelled_retry(client):
    c = client
    assert (
        c.post("/api/upload", headers={"Origin": "https://other.example"}).status_code
        == 403
    )
    assert (
        c.post(
            "/api/upload",
            files={"file": ("book.pdf", b"abc", "application/pdf")},
            data={"turnstileToken": "local-test", "allowExternalAi": "false"},
        ).status_code
        == 415
    )
    key = upload(c)
    data = {"id": key, "revision": 0}
    assert c.post("/api/analyze", json=data).status_code == 422
    start = post(c, "analyze", data)
    previous = main.store.load(key)
    route = f"jobs/{key}/"
    post(c, route + "cancel", {"revision": 0})
    assert main.store.queue(False).count == 0
    assert state(c, key)["state"] == "cancelled"
    res = post(c, route + "retry", {"revision": 0}, "retry")
    assert res["revision"] == 1 and res["expiresAt"] == start["expiresAt"]
    execute(key, 0, previous["task"])
    assert res == state(c, key)
    run()
    assert state(c, key)["state"] == "awaiting_configuration"


def test_recovery_and_orphan_cleanup(client):
    c = client
    key = upload(c)
    post(c, "analyze", {"id": key, "revision": 0})
    s = main.store
    j = s.load(key)
    s.queue(False).remove(j["task"])
    j["queued"] = time.time() - 90
    s.save(j)
    Store().sweep()
    assert s.queue(False).count == 1 and s.load(key)["task"] != j["task"]
    run()
    assert state(c, key)["state"] == "awaiting_configuration"
    s.db.delete("bh:job:" + key)
    Store().sweep()
    assert not (s.root / key).exists()


@pytest.mark.parametrize("reason", ["cancel", "restart", "expiry"])
@pytest.mark.skipif(not os.getenv("EPUBCHECK_JAR"), reason="EPUBCheck required")
def test_active_interruption(client, reason):
    import psutil

    c = client
    key = upload(c)
    post(c, "analyze", {"id": key, "revision": 0})
    run()
    post(c, "convert", config(key), "build")
    s = main.store
    worker = subprocess.Popen(
        [sys.executable, "-m", "backend.workers.runner", "standard"],
        stdout=subprocess.DEVNULL,
    )
    try:
        for _ in range(200):
            job = s.load(key)
            if job["state"] == "validating_epub" and job.get("process"):
                break
            time.sleep(0.05)
        assert job["state"] == "validating_epub", job["state"]
        proc = psutil.Process(job["process"][0])
        assert proc.is_running()
        if reason == "cancel":
            post(c, f"jobs/{key}/cancel", {"revision": 1})
            assert state(c, key)["state"] == "cancelled"
        else:
            worker.kill()
            worker.wait(timeout=5)
            job = s.load(key)
            if reason == "restart":
                job["heartbeat"] = time.time() - 60
            else:
                job["deadline"] = time.time() - 1
            s.db.set("bh:job:" + key, json.dumps(job))
            Store().sweep()
            if reason == "expiry":
                assert c.get("/api/jobs/" + key).status_code == 410
                assert not (s.root / key).exists()
            else:
                assert state(c, key)["error"]["code"] == "worker_lost"
        assert not proc.is_running()
        assert not (s.root / key / job["lease"]).exists()
        execute(key, 1, job["task"])
        assert not s.load(key)["artifacts"]
    finally:
        if worker.poll() is None:
            worker.terminate()
            worker.wait(timeout=5)
    if reason == "restart":
        post(c, f"jobs/{key}/retry", {"revision": 1}, "recovered")
        run()
        assert state(c, key)["state"] == "ready" and state(c, key)["revision"] == 2


@pytest.mark.skipif(not os.getenv("EPUBCHECK_JAR"), reason="EPUBCheck required")
@pytest.mark.parametrize("fmt", ["pdf", "doc", "epub"])
def test_routes(client, fmt, tmp_path):
    from pathlib import Path

    from backend.epub import build
    from examples.pdf_samples import generate

    if fmt == "pdf":
        generate(tmp_path)
        raw = (tmp_path / "illustrated.pdf").read_bytes()
    if fmt == "doc":
        if not Path(".tools/poi").exists():
            pytest.skip("POI required")
        raw = Path("tests/fixtures/styled.doc").read_bytes()
    if fmt == "epub":
        build(prose(tmp_path / "book.docx"), "classic", tmp_path / "book.epub")
        buf = BytesIO()
        with ZipFile(tmp_path / "book.epub") as src, ZipFile(buf, "w") as out:
            for name in src.namelist():
                if name != "mimetype":
                    out.writestr(name, src.read(name))
        raw = buf.getvalue()
    key = upload(client, raw, fmt)
    post(client, "analyze", {"id": key, "revision": 0})
    run(fmt == "pdf")
    assert state(client, key)["state"] == "awaiting_configuration", state(client, key)
    info = client.get("/api/analysis/" + key).json()
    cfg = config(key)
    if fmt == "pdf":
        cfg.update(mode="preserve_layout", template=None)
    if fmt == "epub":
        cfg.update(
            mode="preserve_formatting", template=None, toc="preserve", metadata=None
        )
    assert not info["reviewItems"]
    post(client, "convert", cfg, "build")
    run(fmt == "pdf")
    assert state(client, key)["state"] == "ready", state(client, key)
    if fmt == "epub":
        assert "repairing" in [s["state"] for s in main.store.load(key)["events"]]
    assert client.get("/api/preview/" + key).status_code == 200


@pytest.mark.skipif(not os.getenv("EPUBCHECK_JAR"), reason="EPUBCheck required")
def test_epub_accepts_a_template(client, tmp_path):
    from backend.epub import build

    build(prose(tmp_path / "book.docx"), "classic", tmp_path / "book.epub")
    key = upload(client, (tmp_path / "book.epub").read_bytes(), "epub")
    post(client, "analyze", {"id": key, "revision": 0})
    run()
    info = client.get("/api/analysis/" + key).json()
    assert info["modes"] == ["preserve_formatting", "apply_template"], info["warnings"]
    cfg = dict(config(key), template="modern", toc="preserve")
    post(client, "convert", dict(cfg, metadata=None), "bare", 422)
    keep = dict(cfg, mode="preserve_formatting", template=None)
    post(client, "convert", keep, "extra", 422)
    post(client, "convert", cfg, "restyle")
    run()
    assert state(client, key)["state"] == "ready", state(client, key)
    source = client.get("/api/preview/" + key + "?source=true").json()
    assert "Mara watched" in "".join(source["sections"])
    # The same upload can still be repaired without a template.
    post(client, "convert", dict(keep, metadata=None, revision=1), "repair")
    run()
    assert state(client, key)["state"] == "ready", state(client, key)
    url = "/api/preview/" + key + "?source=true"
    assert client.get(url).status_code == 404


def test_invalid_archive_and_expired_access(client):
    key = upload(client, b"PK\x03\x04bad")
    post(client, "analyze", {"id": key, "revision": 0})
    run()
    j = state(client, key)
    assert j["state"] == "failed" and not j["error"]["retryable"]
    assert not (main.store.root / key / "source.docx").exists()
    post(client, f"jobs/{key}/retry", {"revision": 0}, "retry", 409)
    s = main.store
    record = s.load(key)
    record["deadline"] = time.time() - 1
    s.db.set("bh:job:" + key, json.dumps(record))
    assert client.get("/api/jobs/" + key).status_code == 410
    s.sweep()
    assert not (s.root / key).exists()


def test_live_events_and_checkpoint(client):
    from concurrent.futures import ThreadPoolExecutor

    key = upload(client)
    post(client, "analyze", {"id": key, "revision": 0})
    with ThreadPoolExecutor() as pool:
        stream = pool.submit(
            client.get, f"/api/jobs/{key}/events", headers={"Last-Event-ID": "1"}
        )
        time.sleep(0.2)
        assert not stream.done()
        run()
        response = stream.result(timeout=5)
    assert response.headers["content-type"].startswith("text/event-stream")
    assert [line for line in response.text.splitlines() if line.startswith("id: ")] == [
        "id: 2",
        "id: 3",
        "id: 4",
        "id: 5",
    ]
    record = main.store.load(key)
    (main.store.root / key / record["baseline"] / "book.json").write_bytes(b"changed")
    post(client, "convert", config(key), "changed", 409)
    assert state(client, key)["state"] == "awaiting_configuration"


def test_preview_strips_active_content(tmp_path):
    from backend.epub import build
    from backend.workers.engine import preview

    src = tmp_path / "book.epub"
    dest = tmp_path / "unsafe.epub"
    build(prose(tmp_path / "test.docx"), "modern", src)
    with ZipFile(src) as original, ZipFile(dest, "w") as copy:
        for name in original.namelist():
            raw = original.read(name)
            if name.endswith(".xhtml"):
                raw = raw.replace(
                    b"<body>",
                    b'<body><script>secret()</script><a href="https://example.org" onclick="bad()">Label</a><iframe src="https://example.org"/><style>bad()</style>',
                )
            copy.writestr(name, raw)
    html = preview(dest)
    assert "Label" in html and "Mara watched" in html
    assert all(
        term not in html
        for term in ("secret", "example.org", "onclick", "bad()", "iframe", "<script")
    )


@pytest.mark.skipif(not os.getenv("EPUBCHECK_JAR"), reason="EPUBCheck required")
def test_review_resubmit(client, tmp_path):
    from backend.epub import build

    src = tmp_path / "book.epub"
    build(prose(tmp_path / "test.docx"), "classic", src)
    stream = BytesIO()
    with ZipFile(src) as original, ZipFile(stream, "w") as copy:
        for name in original.namelist():
            if name != "mimetype":
                copy.writestr(name, original.read(name))
    key = upload(client, stream.getvalue(), "epub")
    post(client, "analyze", {"id": key, "revision": 0})
    run()
    cfg = {
        "id": key,
        "revision": 0,
        "toc": "preserve",
        "mode": "preserve_formatting",
        "outputs": ["epub"],
        "autoRepair": False,
    }
    post(client, "convert", cfg, "build")
    run()
    assert state(client, key)["state"] == "awaiting_configuration"
    assert (
        client.get("/api/analysis/" + key).json()["reviewItems"][0]["issueId"]
        == "epub_review"
    )
    cfg.update(revision=1, autoRepair=True)
    post(client, "convert", cfg, "unresolved", 422)
    cfg["decisions"] = [{"issueId": "epub_review", "optionId": "recheck"}]
    post(client, "convert", cfg, "approved")
    run()
    assert state(client, key)["state"] == "ready"


@pytest.mark.parametrize(
    "entry",
    [
        "../path",
        "C:/file",
        "a\\b",
        "a/./b",
        "deep/" * 21 + "a",
        "link",
        "nested",
        "collision",
        "ratio",
    ],
)
def test_archive_guards(entry):
    from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

    from backend.packages import inspect_package

    buf = BytesIO()
    with ZipFile(buf, "w", compression=ZIP_DEFLATED) as z:
        if entry == "link":
            link = ZipInfo("link")
            link.external_attr = 0o120777 << 16
            z.writestr(link, "target")
        elif entry == "nested":
            z.writestr("asset", b"PK\x03\x04")
        elif entry == "collision":
            z.writestr("File", "a")
            z.writestr("file", "b")
        else:
            z.writestr(entry, b"A" * (200000 if entry == "ratio" else 1))
    if entry == r"a\b":
        # Windows normalizes separators when writing a ZIP.
        buf = BytesIO(buf.getvalue().replace(b"a/b", rb"a\b"))
    with ZipFile(buf) as z, pytest.raises(ValueError):
        inspect_package(z)


def test_session_slot_survives_missing_job_cookie(client):
    key = upload(client)
    client.cookies.delete("bh_job")
    response = client.post(
        "/api/upload",
        files={"file": ("book.docx", manuscript(), main.MIMES["docx"])},
        data={"turnstileToken": "local-test", "allowExternalAi": "false"},
    )
    assert response.status_code == 429
    assert client.delete("/api/session/" + key).status_code == 204
    assert upload(client) != key


def test_queue_limit_includes_both_queues(client, monkeypatch):
    from backend.jobs import store

    monkeypatch.setattr(store, "QUEUE_LIMIT", 1)
    key = upload(client)
    queue = main.store.queue(True)
    task = queue.enqueue_call(
        "backend.workers.runner.execute", args=("test", 0, "dummy")
    )
    try:
        post(client, "analyze", {"id": key, "revision": 0}, status=429)
        assert state(client, key)["state"] == "uploaded"
    finally:
        queue.remove(task.id)
        task.delete()


def test_purge_retries_when_windows_file_busy(client, monkeypatch):
    key = upload(client)
    folder = main.store.root / key
    with monkeypatch.context() as patch:

        def locked(path):
            (path / ".bookhiiv").unlink()
            raise PermissionError()

        patch.setattr(shutil, "rmtree", locked)
        assert client.delete("/api/session/" + key).status_code == 204
        assert client.get("/api/jobs/" + key).status_code == 410
        assert main.store.db.get("bh:overdue")
    main.store.sweep()
    assert not folder.exists()


def test_staging_fail_closed(client, monkeypatch):
    monkeypatch.setenv("BOOKHIIV_PROFILE", "staging")
    assert client.get("/health/live").status_code == 200
    assert client.get("/health/ready").status_code == 503
    assert client.get("/api/capabilities").status_code == 403
    monkeypatch.delenv("BOOKHIIV_LOCAL_TOKEN")
    for name, value in [
        ("TURNSTILE_SECRET", "test"),
        ("TURNSTILE_SITE_KEY", "public"),
        ("BOOKHIIV_PROXY", "testclient"),
    ]:
        monkeypatch.setenv(name, value)
    assert client.get("/api/capabilities").status_code == 403
    client.headers["X-BookHiiv-IP"] = "192.0.2.1"
    assert client.get("/api/capabilities").json()["browserToken"] is None
    assert client.post("/api/analyze", json={}).status_code == 503
    for key in ["bh:standard", "bh:cleanup"]:
        main.store.db.set(key, "ok", ex=10)
    main.store.db.delete("bh:overdue")
    assert client.get("/health/ready").status_code == 200
    monkeypatch.setenv("BOOKHIIV_MIN_FREE", str(10**18))
    assert client.get("/health/ready").status_code == 503


@pytest.mark.parametrize(
    "result,status",
    [
        ({"success": True, "hostname": "wrong", "action": "upload"}, 403),
        ({"success": True, "hostname": "localhost", "action": "other"}, 403),
        ({"success": False}, 403),
        (None, 503),
    ],
)
def test_siteverify_fails_closed(result, status, monkeypatch):
    from backend.api import admission
    from backend.jobs.store import Problem

    monkeypatch.setenv("TURNSTILE_SECRET", "fixture")
    monkeypatch.setenv("BOOKHIIV_ORIGIN", ORIGIN)

    def reply(request, timeout):
        assert (
            request.full_url
            == "https://challenges.cloudflare.com/turnstile/v0/siteverify"
        )
        if result is None:
            raise TimeoutError()
        return BytesIO(json.dumps(result).encode())

    monkeypatch.setattr(admission, "urlopen", reply)
    with pytest.raises(Problem) as error:
        admission.verify("test", "192.0.2.1")
    assert error.value.status == status


def analyzed(c, raw, fmt, **options):
    key = upload(c, raw, fmt)
    post(c, "analyze", {"id": key, "revision": 0, **options})
    run(fmt == "pdf")
    return key, state(c, key)


def opened(c, key):
    """Download the current EPUB and return its response and joined page text."""
    revision = state(c, key)["revision"]
    ticket = post(
        c, f"jobs/{key}/ticket", {"revision": revision, "kind": "epub"}, status=200
    )
    res = c.get(
        f"/api/download/{key}?kind=epub",
        headers={"Authorization": "Bearer " + ticket["token"]},
    )
    assert res.status_code == 200
    with ZipFile(BytesIO(res.content)) as z:
        pages = [n for n in z.namelist() if n.endswith(".xhtml")]
        return res, " ".join(z.read(n).decode() for n in pages)


@pytest.mark.parametrize(
    "fmt,code",
    [("pdf", "pdf_locked"), ("docx", "word_damaged"), ("pdf", "pdf_damaged")],
)
def test_refusal_explains_the_cause(client, tmp_path, fmt, code):
    from pypdf import PdfWriter

    from backend.reasons import MESSAGES

    if code == "pdf_locked":
        writer = PdfWriter()
        writer.add_blank_page(300, 400)
        writer.encrypt("synthetic")
        buf = BytesIO()
        writer.write(buf)
        raw = buf.getvalue()
    elif fmt == "pdf":
        raw = b"%PDF-1.7\nprivate words"
    else:
        buf = BytesIO()
        with ZipFile(BytesIO(manuscript())) as src, ZipFile(buf, "w") as out:
            for name in src.namelist():
                data = src.read(name)
                out.writestr(name, data[:80] if name == "word/document.xml" else data)
        raw = buf.getvalue()
    _, snapshot = analyzed(client, raw, fmt)
    assert snapshot["state"] == "failed"
    assert snapshot["error"]["message"] == MESSAGES[code]
    assert snapshot["error"]["stage"] in ("validating", "extracting")
    assert snapshot["adjustable"] is False


def headed_pdf(path):
    from examples.pdf_samples import canvas

    c = canvas(path)
    for i, word in enumerate(["harbour", "lantern", "bridge", "garden", "tower"]):
        c.setFont("Helvetica", 8)
        c.drawString(35, 535, "THE LONG TIDE")
        c.drawString(200, 20, str(i + 1))
        c.setFont("Helvetica", 12)
        c.drawString(35, 480, f"Mara walked to the {word} and waited there.")
        c.showPage()
    c.save()
    return path.read_bytes()


@pytest.mark.skipif(not os.getenv("EPUBCHECK_JAR"), reason="EPUBCheck required")
def test_running_headers_and_language(client, tmp_path):
    c = client
    key, snapshot = analyzed(c, headed_pdf(tmp_path / "book.pdf"), "pdf", language="fr")
    assert snapshot["state"] == "awaiting_configuration", snapshot
    info = c.get("/api/analysis/" + key).json()
    assert info["metadata"]["language"] == "fr"
    assert info["runningMatter"]["pages"] == 5
    assert info["runningMatter"]["example"] == "THE LONG TIDE"
    cfg = dict(config(key), removeRunning=True)
    post(c, "convert", dict(cfg, mode="preserve_layout", template=None), "bad", 422)
    post(c, "convert", dict(cfg, chapters={"missing": True}), "worse", 422)
    post(c, "convert", cfg, "trimmed")
    run(True)
    assert state(c, key)["state"] == "ready", state(c, key)
    _, text = opened(c, key)
    assert "LONG TIDE" not in text and "to the lantern and" in text
    source = c.get(f"/api/preview/{key}?source=true").json()["sections"]
    assert "LONG TIDE" not in " ".join(source)
    post(c, "convert", dict(cfg, revision=1, removeRunning=False), "kept")
    run(True)
    assert state(c, key)["state"] == "ready", state(c, key)
    assert opened(c, key)[1].count("LONG TIDE") == 5


@pytest.mark.skipif(not os.getenv("EPUBCHECK_JAR"), reason="EPUBCheck required")
@pytest.mark.parametrize("mode", ["apply_template", "preserve_formatting"])
def test_chapter_choices_and_file_name(client, mode):
    c = client
    doc = Document()
    doc.add_heading("Chapter 1", level=1)
    doc.add_paragraph("The tide turned.")
    doc.add_paragraph().add_run("The Lamp Room").bold = True
    doc.add_paragraph("A bell rang.")
    buf = BytesIO()
    doc.save(buf)
    key, _ = analyzed(c, buf.getvalue(), "docx")
    rows = c.get("/api/analysis/" + key).json()["chapters"][mode]
    assert [(r["label"], r["detected"]) for r in rows] == [
        ("Chapter 1", True),
        ("The Lamp Room", False),
    ]
    cfg = dict(
        config(key),
        mode=mode,
        template="classic" if mode == "apply_template" else None,
        chapters={rows[1]["id"]: True},
        metadata=dict(META, title="Tide: L\u2019\u00e9t\u00e9?"),
    )
    post(c, "convert", dict(cfg, removeRunning=True), "bad", 422)
    post(c, "convert", cfg, "build")
    run()
    assert state(c, key)["state"] == "ready", state(c, key)
    res, _ = opened(c, key)
    with ZipFile(BytesIO(res.content)) as z:
        nav = z.read("EPUB/nav.xhtml").decode()
    assert "The Lamp Room" in nav
    assert res.headers["content-disposition"].endswith(
        "filename*=UTF-8''Tide%20L%E2%80%99%C3%A9t%C3%A9.epub"
    )


def test_failed_conversion_can_change_settings(client):
    from backend.reasons import MESSAGES

    c = client
    key, _ = analyzed(c, manuscript(), "docx")
    post(c, "convert", config(key), "build")
    model = main.store.root / key / main.store.load(key)["baseline"] / "book.json"
    original = model.read_bytes()
    model.write_bytes(original + b" ")
    run()
    snapshot = state(c, key)
    assert snapshot["state"] == "failed", snapshot
    assert snapshot["error"]["message"] == MESSAGES["content_check"]
    assert snapshot["adjustable"] is True
    model.write_bytes(original)
    assert c.get("/api/analysis/" + key).status_code == 200
    again = dict(config(key, snapshot["revision"]), template="modern")
    assert post(c, "convert", again, "second")["state"] != "failed"
