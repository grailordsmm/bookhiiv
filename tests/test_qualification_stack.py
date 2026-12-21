"""Regression checks for the private qualification stack."""

import os
import shutil
import ssl
import subprocess
import sys
import time

import httpx2
import psutil
import pytest

from examples.qualify_jobs import port, stop, tls


def test_stop_reaps_nested_worker(tmp_path):
    marker = tmp_path / "child.pid"
    script = """
import subprocess, sys, time
from pathlib import Path
worker = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
Path(sys.argv[1]).write_text(str(worker.pid))
time.sleep(60)
"""
    launcher = subprocess.Popen([sys.executable, "-c", script, str(marker)])
    try:
        for _ in range(200):
            if marker.exists() and marker.stat().st_size:
                break
            time.sleep(0.05)
        child = psutil.Process(int(marker.read_text()))
    finally:
        stop(launcher)
    assert not child.is_running()


@pytest.mark.skipif(not shutil.which("caddy"), reason="Caddy required")
def test_proxy_failure_omits_request(tmp_path):
    cert, key = tls(tmp_path)
    origin = f"https://localhost:{port()}"
    env = dict(
        os.environ,
        BOOKHIIV_ORIGIN=origin,
        API_UPSTREAM=f"127.0.0.1:{port()}",
        TLS_CERT=cert.as_posix(),
        TLS_KEY=key.as_posix(),
        WEB_ROOT=tmp_path.as_posix(),
        BIND_IP="127.0.0.1",
    )
    log = tmp_path / "errors.log"
    with log.open("wb") as stream:
        proxy = subprocess.Popen(
            ["caddy", "run", "--config", "deploy/Caddyfile"],
            env=env,
            stdout=stream,
            stderr=stream,
        )
        try:
            with httpx2.Client(
                verify=ssl.create_default_context(cafile=str(cert)), trust_env=False
            ) as client:
                for _ in range(50):
                    try:
                        response = client.get(
                            origin + "/api/jobs/private-canary/events",
                            headers={"X-CSRF-Token": "secret-canary"},
                        )
                        break
                    except httpx2.ConnectError:
                        time.sleep(0.1)
                else:
                    pytest.fail("Caddy did not start")
                assert response.status_code == 502
                assert client.get(origin + "/favicon.ico").status_code == 204
        finally:
            stop(proxy)
    text = log.read_text(encoding="utf8")
    assert "http.log.error" in text
    assert "private-canary" not in text and "secret-canary" not in text
