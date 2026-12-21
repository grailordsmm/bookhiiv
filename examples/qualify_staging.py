"""Private Windows staging harness. Use synthetic files and an offline Siteverify fixture."""

import json
import os
import secrets
import shutil
import socket
import ssl
import time
from io import BytesIO
from pathlib import Path
from urllib.parse import parse_qs

import httpx2
from redis import Redis

from .qualify_jobs import exercise, service

if os.getenv("TURNSTILE_SITE_KEY") == "isolated-fixture" and __name__ != "__main__":
    from backend.api import admission, main

    app = main.app

    def fixture(request, timeout):
        fields = parse_qs(request.data.decode())
        ok = (
            fields["secret"] == [os.environ["TURNSTILE_SECRET"]]
            and fields["response"] == ["synthetic-success"]
            and fields["remoteip"] == ["127.0.0.1"]
        )
        return BytesIO(
            json.dumps(
                {"success": ok, "hostname": "localhost", "action": "upload"}
            ).encode()
        )

    admission.urlopen = fixture


def isolation(root):
    from backend.workers.windows import run, user

    runtime = root / "runtime"
    shutil.copy("examples/isolation_probe.py", runtime / "isolation_probe.py")
    neighbor = root / "neighbor"
    neighbor.mkdir()
    (neighbor / "private").write_text("private")
    work = root / "probe" / secrets.token_hex(24)
    work.mkdir(parents=True)
    (work.parent / "source.docx").write_bytes(b"probe")
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        with socket.create_connection(listener.getsockname(), timeout=2):
            listener.accept()[0].close()
        (work / "port").write_text(str(listener.getsockname()[1]))
        try:
            code = run(work, runtime, "isolation_probe")
            assert code == 0 and (work / "result").is_file(), code
            listener.settimeout(0.25)
            try:
                listener.accept()[0].close()
            except TimeoutError:
                pass
            else:
                raise AssertionError("Sandbox reached the host listener")
        finally:
            user.DeleteAppContainerProfile("BookHiiv." + work.name)
    return json.loads((work / "timings.json").read_text())


def browser_test(origin, secret, root):
    from playwright.sync_api import expect, sync_playwright

    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.getenv("CHROMIUM_PATH"))
        page = browser.new_page(ignore_https_errors=True)
        page.set_default_timeout(15000)
        page.route(
            "https://challenges.cloudflare.com/**",
            lambda route: route.fulfill(
                content_type="text/javascript",
                body="window.turnstile={render:(node,options)=>{options.callback("
                + json.dumps(secret)
                + ");return 'fixture'},remove:()=>{}}",
            ),
        )
        page.goto(origin)
        expect(page.get_by_role("button", name="Select file")).to_be_enabled()
        page.locator("#browse").set_input_files("out/sample.docx")
        page.get_by_role("button", name="Continue", exact=True).click()
        expect(page.locator("h1")).to_contain_text("at a glance", timeout=25000)
        page.get_by_role("button", name="Start over", exact=True).click()
        expect(page.get_by_role("button", name="Select file")).to_be_enabled()
        assert not list((root / "jobs").iterdir())
        browser.close()


def main():
    with service(staging=True) as (origin, _, cert, root, url):
        secret = "synthetic-success"
        isolation(root)
        browser_test(origin, secret, root)
        db = Redis.from_url(url)
        with httpx2.Client(
            base_url=origin,
            verify=ssl.create_default_context(cafile=str(cert)),
            timeout=45,
            trust_env=False,
            headers={"Origin": origin, "X-BookHiiv-IP": "192.0.2.1"},
        ) as c:
            assert "BookHiiv" in c.get("/").raise_for_status().text
            caps = c.get("/api/capabilities").raise_for_status().json()
            assert caps["inputs"] == ["docx", "epub"] and not caps["browserToken"]
            c.headers["X-CSRF-Token"] = caps["csrfToken"]

            def send(proof):
                return c.post(
                    "/api/upload",
                    files={
                        "file": (
                            "sample.docx",
                            Path("out/sample.docx").read_bytes(),
                            "application/octet-stream",
                        )
                    },
                    data={"turnstileToken": proof, "allowExternalAi": "false"},
                )

            assert send("invalid").status_code == 403
            assert not list((root / "jobs").iterdir())
            report = exercise(c, secret)
            assert not list((root / "jobs").iterdir())
            job = send(secret).raise_for_status().json()["id"]
            assert send(secret).status_code == 429
            db.delete("bh:job:" + job)
            for _ in range(60):
                if not (root / "jobs" / job).exists():
                    break
                time.sleep(0.1)
            assert not (root / "jobs" / job).exists()
            active = send(secret).raise_for_status().json()["id"]
            c.post(
                "/api/analyze",
                json={"id": active, "revision": 0},
                headers={"Idempotency-Key": "expiry"},
            ).raise_for_status()
            for _ in range(250):
                record = json.loads(db.get("bh:job:" + active))
                if (
                    record.get("process")
                    and (root / "jobs" / active / record["lease"] / "sandbox").exists()
                ):
                    break
                time.sleep(0.04)
            else:
                raise AssertionError("Sandbox never started")
            with db.lock("bh:lock:" + active, timeout=10):
                record = json.loads(db.get("bh:job:" + active))
                assert record.get("process")
                record["deadline"] = time.time() - 1
                db.set("bh:job:" + active, json.dumps(record))
            assert c.get("/api/jobs/" + active).status_code == 410
            for _ in range(100):
                if not (root / "jobs" / active).exists():
                    break
                time.sleep(0.1)
            assert not (root / "jobs" / active).exists()
            assert [send("invalid").status_code for _ in range(2)] == [403, 429]
            # A new session still shares the loopback IP budget.
            c.cookies.clear()
            c.headers["X-CSRF-Token"] = (
                c.get("/api/capabilities").raise_for_status().json()["csrfToken"]
            )
            assert [send("invalid").status_code for _ in range(5)] == [
                403,
                403,
                403,
                403,
                429,
            ]
            report["ipRate"] = True
            report["activeExpiry"] = True
            report.update(
                chromiumUploadAndReset=True,
                sandbox="AppContainer + Job Object",
                neighborDenied=True,
                socketDenied=True,
                sourceWriteDenied=True,
                proxy="Caddy HTTPS",
                challenge="offline fixture",
                rate=True,
                orphan=True,
                storagePurged=True,
            )
            out = Path("out/staging-qualification")
            out.mkdir(parents=True, exist_ok=True)
            (out / "report.json").write_text(json.dumps(report, indent=2))
            print(report)


if __name__ == "__main__":
    main()
