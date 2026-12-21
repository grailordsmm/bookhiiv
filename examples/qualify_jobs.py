"""Run a disposable HTTPS qualification on loopback with real Redis and RQ."""

import json
import os
import secrets
import shutil
import socket
import ssl
import subprocess
import sys
import time
from contextlib import ExitStack, contextmanager
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory

import httpx2
import psutil
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from docx import Document
from redis import Redis
from redis.exceptions import RedisError


def port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def tls(folder):
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, "localhost")])
    now = datetime.now(UTC)
    cert = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(minutes=1))
        .not_valid_after(now + timedelta(hours=1))
        .add_extension(
            x509.SubjectAlternativeName([x509.DNSName("localhost")]), critical=False
        )
        .sign(key, hashes.SHA256())
    )
    pem = folder / "cert.pem"
    private = folder / "key.pem"
    pem.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    private.write_bytes(
        key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
    )
    return pem, private


def exercise(client, secret):
    for _ in range(100):
        try:
            caps = client.get("/api/capabilities").raise_for_status().json()
            break
        except httpx2.ConnectError:
            time.sleep(0.1)
    else:
        raise RuntimeError("API did not start")
    client.headers["X-CSRF-Token"] = caps["csrfToken"]
    src = Document()
    src.add_heading("Chapter 1", level=1)
    src.add_paragraph("The lantern swayed in the wind.")
    buf = BytesIO()
    src.save(buf)
    uploaded = (
        client.post(
            "/api/upload",
            files={"file": ("sample.docx", buf.getvalue(), "application/octet-stream")},
            data={"turnstileToken": secret, "allowExternalAi": "false"},
        )
        .raise_for_status()
        .json()
    )
    key = uploaded["id"]
    jobs = "/api/jobs/" + key
    sequence = 1
    states = ["uploaded"]
    for route, body in [
        ("analyze", {"revision": 0}),
        (
            "convert",
            {
                "revision": 0,
                "mode": "apply_template",
                "template": "modern",
                "metadata": {"title": "Lantern", "author": "Lee", "language": "en"},
                "outputs": ["epub"],
            },
        ),
    ]:
        client.post(
            "/api/" + route,
            json={"id": key, **body},
            headers={"Idempotency-Key": route},
        ).raise_for_status()
        with client.stream(
            "GET", jobs + "/events", headers={"Last-Event-ID": str(sequence)}
        ) as response:
            response.raise_for_status()
            for line in response.iter_lines():
                if line.startswith("data: "):
                    event = json.loads(line[6:])
                    assert event["sequence"] == sequence + 1
                    sequence += 1
                    states.append(event["state"])
        assert states[-1] == (
            "ready" if route == "convert" else "awaiting_configuration"
        ), states
    preview = client.get("/api/preview/" + key).raise_for_status()
    assert "lantern swayed" in preview.text
    assert "sandbox; default-src 'none'" in preview.headers["Content-Security-Policy"]
    replay = client.get(
        jobs + "/events", headers={"Last-Event-ID": str(sequence - 1)}
    ).raise_for_status()
    assert replay.text.count("event: job") == 1 and f"id: {sequence}" in replay.text
    assert (
        client.get(
            "/api/preview/" + key, headers={"Cookie": "bh_session=unauthorized"}
        ).status_code
        == 404
    )
    files = {}
    for kind in ("epub", "report"):
        ticket = (
            client.post(jobs + "/ticket", json={"revision": 1, "kind": kind})
            .raise_for_status()
            .json()
        )
        files[kind] = (
            client.get(
                "/api/download/" + key,
                params={"kind": kind},
                headers={"Authorization": "Bearer " + ticket["token"]},
            )
            .raise_for_status()
            .content
        )
    report = json.loads(files["report"])
    assert sha256(files["epub"]).hexdigest() == report["sha256"]
    assert client.delete("/api/session/" + key).status_code == 204
    assert client.get(jobs).status_code == 410
    return {
        "transport": "loopback HTTPS",
        "states": states,
        "checkedBytes": len(files["epub"]),
        "epubcheck": report["checks"][-1],
        "downloadHashMatched": True,
        "reconnect": True,
        "previewCsp": True,
        "foreignPreviewDenied": True,
        "revoked": True,
    }


def stop(proc):
    if proc.poll() is None:
        # On Windows a venv launcher can outlive or orphan the real worker.
        # Wait for its descendants to release the disposable runtime DLLs.
        try:
            children = psutil.Process(proc.pid).children(recursive=True)
        except psutil.NoSuchProcess:
            children = []
        proc.terminate()
        for child in reversed(children):
            try:
                child.kill()
            except psutil.NoSuchProcess:
                pass
        proc.wait(timeout=10)
        psutil.wait_procs(children, timeout=10)


@contextmanager
def service(web=False, http_port=None, staging=False):
    exe = os.getenv("BOOKHIIV_TEST_REDIS") or shutil.which("redis-server")
    if not exe or not Path(os.environ.get("EPUBCHECK_JAR", "")).is_file():
        sys.exit("Configure BOOKHIIV_TEST_REDIS and EPUBCHECK_JAR")
    with TemporaryDirectory() as folder, ExitStack() as stack:
        root = Path(folder)
        secret = secrets.token_hex(24)
        redis_port = port()
        url = f"redis://127.0.0.1:{redis_port}/0"
        proc = subprocess.Popen(
            [
                exe,
                "--port",
                str(redis_port),
                "--bind",
                "127.0.0.1",
                "--save",
                "",
                "--appendonly",
                "no",
            ],
            cwd=root,
            stdout=subprocess.DEVNULL,
        )
        stack.callback(stop, proc)
        for _ in range(50):
            if proc.poll() is not None:
                raise RuntimeError("Redis failed")
            try:
                Redis.from_url(url).ping()
                break
            except RedisError:
                time.sleep(0.1)
        api_port = http_port or port()
        origin = ("http" if http_port else "https") + f"://localhost:{api_port}"
        env = dict(
            os.environ,
            BOOKHIIV_LOCAL_TOKEN=secret,
            BOOKHIIV_LOCAL_WEB="1" if web else "0",
            BOOKHIIV_STORAGE=str(root / "jobs"),
            BOOKHIIV_ORIGIN=origin,
            BOOKHIIV_REDIS=url,
        )
        cert, key = tls(root)
        if staging:
            from tools.staging_runtime import prepare

            env["BOOKHIIV_RUNTIME"] = str(prepare(root / "runtime"))
            env.pop("BOOKHIIV_LOCAL_TOKEN")
            env.update(
                BOOKHIIV_PROFILE="staging",
                BOOKHIIV_PROXY="127.0.0.1",
                TURNSTILE_SECRET=secret,
                TURNSTILE_SITE_KEY="isolated-fixture",
                API_UPSTREAM=f"127.0.0.1:{port()}",
                TLS_CERT=cert.as_posix(),
                TLS_KEY=key.as_posix(),
                WEB_ROOT=Path("apps/web/out").resolve().as_posix(),
                BIND_IP="127.0.0.1",
            )
            caddy_env = {k: v for k, v in env.items() if k != "TURNSTILE_SECRET"}
            proc = subprocess.Popen(
                ["caddy", "run", "--config", "deploy/Caddyfile"],
                env=caddy_env,
                stdout=subprocess.DEVNULL,
            )
            stack.callback(stop, proc)
            api_port = int(env["API_UPSTREAM"].split(":")[-1])
        for args in [
            ["backend.workers.runner", "standard"],
            ["backend.workers.runner", "cleanup"],
            *([["backend.workers.runner", "heavy"]] if web else []),
            [
                "uvicorn",
                "examples.qualify_staging:app" if staging else "backend.api.main:app",
                "--host",
                "127.0.0.1",
                "--port",
                str(api_port),
                *(
                    []
                    if http_port or staging
                    else ["--ssl-certfile", str(cert), "--ssl-keyfile", str(key)]
                ),
                "--no-proxy-headers",
                "--no-access-log",
                "--log-level",
                "error",
            ],
        ]:
            process_env = env.copy()
            if args[0] != "uvicorn":
                process_env.pop("TURNSTILE_SECRET", None)
            proc = subprocess.Popen(
                [sys.executable, "-m", *args],
                env=process_env,
                stdout=subprocess.DEVNULL,
            )
            stack.callback(stop, proc)
        if staging:
            with httpx2.Client(
                base_url=f"http://127.0.0.1:{api_port}", trust_env=False
            ) as probe:
                for _ in range(300):
                    try:
                        if probe.get("/health/ready").status_code == 200:
                            break
                    except httpx2.ConnectError:
                        pass
                    time.sleep(0.1)
                else:
                    raise RuntimeError("Staging not ready")
        yield origin, secret, cert, root, url


def main():
    with service() as (origin, secret, cert, root, _):
        with httpx2.Client(
            base_url=origin,
            verify=ssl.create_default_context(cafile=str(cert)),
            timeout=35,
            trust_env=False,
            headers={"Origin": origin},
        ) as client:
            report = exercise(client, secret)
        assert not list((root / "jobs").iterdir())
        report["storagePurged"] = True
        out = Path("out/jobs-qualification")
        out.mkdir(parents=True, exist_ok=True)
        (out / "report.json").write_text(json.dumps(report, indent=2), encoding="utf8")
        print(report)


if __name__ == "__main__":
    main()
