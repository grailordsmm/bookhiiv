"""Real browser checks using synthetic books, disposable Redis, HTTPS and RQ."""

import base64
import json
import os
import time
from hashlib import sha256
from pathlib import Path

from docx import Document
from playwright.sync_api import Error as BrowserError
from playwright.sync_api import expect, sync_playwright
from redis import Redis

from .qualify_jobs import service


def main():
    folder = Path("out/web-qualification")
    folder.mkdir(parents=True, exist_ok=True)
    source = folder / "Harbour.docx"
    doc = Document()
    doc.core_properties.title = "The Harbour"
    doc.core_properties.author = "Lee Park"
    for number, text in [(1, "The tide turned."), (2, "A bell rang out.")]:
        doc.add_heading(f"Chapter {number}", level=1)
        doc.add_paragraph(text)
    doc.save(source)
    with service(web=True) as (origin, _, _, root, url), sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.getenv("CHROMIUM_PATH"))
        page = browser.new_page(ignore_https_errors=True)
        page.set_default_timeout(12000)
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on("console", lambda m: print(m.text[:160]) if m.type == "error" else None)
        page.on("dialog", lambda d: d.accept())

        def button(name):
            return page.get_by_role("button", name=name, exact=True)

        def shot(name):
            page.evaluate("document.fonts.ready")
            for width, height in [(390, 844), (1440, 900)]:
                page.set_viewport_size({"width": width, "height": height})
                page.evaluate("window.scrollTo(0,0)")
                assert page.evaluate(
                    "document.documentElement.scrollWidth <= innerWidth"
                ), name
                page.screenshot(path=str(folder / f"{name}-{width}.png"))

        page.route(
            "**/api/capabilities", lambda r: r.fulfill(status=503, body="Offline")
        )
        for _ in range(50):
            try:
                page.goto(origin)
                break
            except BrowserError:
                time.sleep(0.1)
        try:
            expect(page.locator("main [role=alert]")).to_contain_text("connect")
            page.unroute("**/api/capabilities")
            button("Try again").click()
            expect(button("Select file")).to_be_enabled()
            expect(page.locator("main [role=alert]")).to_have_count(0)
            expect(page.locator("header, link[rel~=icon]")).to_have_count(0)
            assert page.request.get(origin + "/favicon.ico").status == 204
            shot("landing")
            expect(button("Select file")).to_have_css(
                "background-color", "rgb(229, 50, 45)"
            )
            expect(page.locator(".hero .formats")).to_be_visible()
            expect(page.locator(".drop")).to_contain_text("50 MB")
            expect(page.locator(".features article")).to_have_count(3)
            expect(page.locator(".providers")).to_have_count(0)

            for ext in ("idml", "indd"):
                expect(page.locator("main")).not_to_contain_text(ext.upper())
                page.locator("#browse").set_input_files(
                    {
                        "name": f"bad.{ext}",
                        "mimeType": "application/octet-stream",
                        "buffer": b"bad",
                    }
                )
                expect(page.locator("main [role=alert]")).to_contain_text(
                    "Unsupported file"
                )
                button("Dismiss").click()
                expect(page.locator("main [role=alert]")).to_have_count(0)
                expect(button("Select file")).to_be_focused()
            button("Select file").focus()
            with page.expect_file_chooser() as chooser:
                page.keyboard.press("Enter")
            chooser.value.set_files(source)
            expect(page.locator(".supported h3")).to_have_text("DOCX to EPUB")
            expect(page.locator("main [role=alert]")).to_have_count(0)
            shot("upload")
            button("Continue").click()
            expect(page.locator("h1")).to_contain_text("at a glance", timeout=20000)
            shot("analysis")
            button("Continue").click()
            expect(page.locator("input[value=preserve_layout]")).to_be_disabled()
            expect(page.get_by_text("Suggested")).to_have_count(0)
            page.locator("input[value=apply_template]").check()
            page.locator("input[value=modern]").check()
            shot("format")
            button("Continue").click()
            page.locator("input[name=title]").fill("The Harbour at Dawn")
            button("Back").click()
            expect(page.locator("input[value=modern]")).to_be_checked()
            button("Continue").click()
            expect(page.locator("input[name=title]")).to_have_value(
                "The Harbour at Dawn"
            )
            shot("configure")
            button("Continue").click()
            shot("convert")
            button("Convert to EPUB").click()
            expect(button("Cancel")).to_be_visible()
            page.reload()
            expect(button("Download EPUB")).to_be_visible(timeout=30000)
            frame = page.frame_locator("iframe")
            expect(frame.locator("body")).to_contain_text("The tide turned.")
            expect(frame.locator("body")).to_have_attribute("data-reader", "epubjs")
            page.get_by_label("Table of contents").select_option("1")
            expect(frame.locator("body")).to_contain_text("A bell rang out.")
            button("Narrow").click()
            assert page.locator("iframe").bounding_box()["width"] <= 320
            button("Wide").click()
            page.get_by_text("Compare extracted text").click()
            expect(page.locator(".original")).to_contain_text("A bell rang out.")
            page.get_by_text("Compare extracted text").click()
            shot("download")
            expect(page.get_by_text("0 initial findings", exact=False)).to_have_count(0)

            def download(name):
                with page.expect_download() as event:
                    button(name).click()
                return event.value.path().read_bytes()

            checked = []
            for revision in [1, 2]:
                raw = download("Download EPUB")
                report = json.loads(download("Download QA report"))
                assert (
                    report["sha256"] == sha256(raw).hexdigest()
                    and report["revision"] == revision
                )
                checked.append(report["design"])
                if revision == 1:
                    button("Adjust formatting").click()
                    page.locator("input[value=elegant]").check()
                    button("Continue").click()
                    button("Continue").click()
                    page.route("**/events", lambda route: route.abort())
                    button("Convert to EPUB").click()
                    expect(button("Download EPUB")).to_be_visible(timeout=30000)
            assert checked == ["modern", "elegant"]
            button("Delete files").click()
            expect(button("Select file")).to_be_enabled()
            assert not list((root / "jobs").iterdir())
            page.unroute("**/events")
            raw_source = folder / "Unstyled.docx"
            raw_doc = Document()
            for line in (
                "THE LAST HORIZON",
                "A Novel",
                "Emily Carter",
                "© 2026 Emily Carter. All rights reserved.",
                "For my mother.",
                "ONE",
                "The Beginning",
                "The morning sun rose over the mountains.",
                "TWO",
                "The Road",
                "The trail led down to the valley.",
            ):
                if line.startswith(("©", "For my", "ONE", "TWO")):
                    raw_doc.add_page_break()
                raw_doc.add_paragraph(line)
            raw_doc.save(raw_source)
            page.locator("#browse").set_input_files(raw_source)
            button("Continue").click()
            expect(page.locator("h1")).to_contain_text("at a glance", timeout=20000)
            expect(page.locator("main")).to_contain_text("Chapters")
            expect(page.locator(".facts details")).to_have_count(0)
            shot("structure")
            button("Continue").click()
            page.locator("input[value=apply_template]").check()
            page.locator("input[value=classic]").check()
            button("Continue").click()
            expect(page.locator("input[name=title]")).to_have_value("THE LAST HORIZON")
            expect(page.locator("input[name=author]")).to_have_value("Emily Carter")
            expect(page.locator("form input[type=checkbox]")).to_have_count(0)
            expect(page.locator("form details")).to_have_count(0)
            button("Continue").click()
            button("Convert to EPUB").click()
            expect(button("Download EPUB")).to_be_visible(timeout=30000)
            report = json.loads(download("Download QA report"))
            assert report["sections"] == 5
            assert report["options"]["autoRepair"] is True
            assert report["elementCounts"]["dedication"] == 1
            assert report["wordLayout"]["manualBreaks"] == 4
            assert report["sha256"] == sha256(download("Download EPUB")).hexdigest()
            button("Delete files").click()
            expect(button("Select file")).to_be_enabled()
            page.set_viewport_size({"width": 390, "height": 844})
            expect(page.locator(".mobile-step")).to_be_hidden()
            page.locator(".drop").evaluate(
                """(target, data) => {
                const transfer = new DataTransfer();
                transfer.items.add(new File([Uint8Array.from(atob(data), c => c.charCodeAt(0))], "sample.docx"));
                target.dispatchEvent(new DragEvent('drop',{dataTransfer:transfer,bubbles:true}));
            }""",
                base64.b64encode(source.read_bytes()).decode(),
            )

            def enter(name):
                target = button(name)
                expect(target).to_be_enabled(timeout=20000)
                for _ in range(40):
                    if target.evaluate("el => document.activeElement === el"):
                        page.keyboard.press("Enter")
                        return
                    page.keyboard.press("Tab")
                raise AssertionError(name)

            enter("Continue")
            expect(page.locator("h1")).to_contain_text("at a glance", timeout=20000)
            enter("Continue")
            expect(page.locator("input[value=preserve_layout]")).to_be_disabled()
            enter("Continue")
            expect(page.locator("input[name=title]")).to_have_value("The Harbour")
            enter("Continue")
            enter("Convert to EPUB")
            enter("Cancel")
            enter("Retry")
            expect(button("Download EPUB")).to_be_visible(timeout=30000)
            assert download("Download EPUB").startswith(b"PK")
            db = Redis.from_url(url)
            job_id = page.request.get(origin + "/api/capabilities").json()[
                "currentJob"
            ]["id"]
            key = "bh:job:" + job_id
            job = json.loads(db.get(key))
            job["deadline"] = time.time() + 3
            db.set(key, json.dumps(job), keepttl=True)
            page.reload()
            expect(page.locator("main [role=alert]")).to_contain_text("expired")
            button("Dismiss").click()
            expect(button("Select file")).to_be_focused()
            expect(page.locator("main [role=alert]")).to_have_count(0)
            for _ in range(60):
                if not list((root / "jobs").iterdir()):
                    break
                time.sleep(0.1)
            assert not list((root / "jobs").iterdir())
            assert not errors, errors
            (folder / "report.json").write_text(
                json.dumps(
                    {
                        "browser": browser.version,
                        "fixture": source.name,
                        "widths": [390, 1440],
                        "verifiedRevisionHashes": checked,
                        "passed": [
                            "capability outage and recovery",
                            "dismiss errors and restore focus",
                            "file-specific guidance",
                            "unlabeled Word structure and preset conversion",
                            "file picker",
                            "drop",
                            "disabled layout",
                            "Back",
                            "refresh",
                            "preview",
                            "polling",
                            "delete",
                            "keyboard navigation",
                            "cancel",
                            "retry",
                            "expiry cleanup",
                        ],
                    },
                    indent=2,
                ),
                encoding="utf-8",
            )
            print("Verified", checked)
        except Exception:
            print("Errors", errors, page.locator("body").inner_text()[:460])
            page.screenshot(path=str(folder / "failure.png"))
            raise
        finally:
            browser.close()


if __name__ == "__main__":
    main()
