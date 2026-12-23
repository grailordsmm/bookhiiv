"""Real browser checks using synthetic books, disposable Redis, HTTPS and RQ."""

import base64
import json
import os
import time
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

from docx import Document
from PIL import Image
from playwright.sync_api import Error as BrowserError
from playwright.sync_api import expect, sync_playwright
from pypdf import PdfWriter
from redis import Redis

from .pdf_samples import canvas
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
        for line in range(1, 26):
            doc.add_paragraph(f"Wave {line} rolled past the harbour wall. " * 6)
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
                "background-color", "rgb(212, 42, 37)"
            )
            expect(page.locator(".hero .formats")).to_be_visible()
            expect(page.locator(".drop")).to_contain_text("50 MB")
            expect(page.locator(".features article")).to_have_count(3)
            for removed in ("Privacy", "Terms"):
                expect(page.get_by_text(removed, exact=True)).to_have_count(0)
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
            expect(page.locator(".supported h2")).to_have_text("DOCX to EPUB")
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
            expect(frame.locator("body")).to_have_attribute("data-reader", "foliate")
            status = page.locator(".pager [role=status]")
            contents = page.get_by_label("Table of contents")
            expect(button("Previous page")).to_be_disabled()
            seen = set()
            while button("Next page").is_enabled():
                before = (contents.input_value(), status.inner_text())
                seen.add(before)
                button("Next page").click()
                page.wait_for_function(
                    """([i, s]) => document.querySelector('.reader select').value !== i
                    || document.querySelector('.pager [role=status]').innerText !== s""",
                    arg=list(before),
                )
            assert len({i for i, _ in seen}) > 1 and len(seen) > 2
            expect(status).to_contain_text("in this section")
            # A tap at the left edge and the arrow keys turn pages too.
            box = page.locator("iframe").bounding_box()
            before = status.inner_text()
            page.locator("iframe").click(position={"x": 12, "y": box["height"] / 2})
            expect(status).not_to_have_text(before)
            page.keyboard.press("ArrowRight")
            expect(status).to_have_text(before)
            assert frame.locator(".page").evaluate(
                """flow => { const box = flow.getBoundingClientRect(),
                    walker = document.createTreeWalker(flow, 4),
                    at = x => Math.floor((x - box.left) / box.width);
                while (walker.nextNode()) { const range = document.createRange();
                    range.selectNodeContents(walker.currentNode);
                    for (const r of range.getClientRects()) if (r.bottom > box.bottom + 1
                        || at(r.left) !== at(r.right - 1)) return false; }
                return true; }"""
            )
            page.get_by_label("Table of contents").select_option("1")
            expect(frame.locator("body")).to_contain_text("A bell rang out.")
            for name in ("Narrow", "Wide", "Download QA report"):
                expect(button(name)).to_have_count(0)
            expect(page.get_by_text("Compare extracted text")).to_have_count(0)
            shot("download")
            expect(page.get_by_text("0 initial findings", exact=False)).to_have_count(0)

            def download(name):
                with page.expect_download() as event:
                    button(name).click()
                return event.value.path().read_bytes()

            def qa():
                """Read the report the page itself uses through the public API."""
                return page.evaluate(
                    """async () => {
                    const caps = await (await fetch('/api/capabilities')).json();
                    const { id, revision } = caps.currentJob;
                    const ticket = await (await fetch(`/api/jobs/${id}/ticket`, {
                        method: 'POST',
                        headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': caps.csrfToken },
                        body: JSON.stringify({ kind: 'report', revision }),
                    })).json();
                    return (await fetch(`/api/download/${id}?kind=report`, {
                        headers: { Authorization: 'Bearer ' + ticket.token },
                    })).json();
                }"""
                )

            checked = []
            for revision in [1, 2]:
                raw = download("Download EPUB")
                report = qa()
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

            # A book made here can come back, be repaired and then restyled.
            (folder / "Again.epub").write_bytes(raw)
            page.locator("#browse").set_input_files(folder / "Again.epub")
            button("Continue").click()
            expect(page.locator("h1")).to_contain_text("at a glance", timeout=20000)
            button("Continue").click()
            expect(page.locator("input[value=preserve_formatting]")).to_be_checked()
            button("Continue").click()
            expect(page.locator("input[name=title]")).not_to_be_editable()
            button("Continue").click()
            button("Convert to EPUB").click()
            expect(button("Download EPUB")).to_be_visible(timeout=30000)
            assert qa()["route"] == "native"
            page.reload()
            expect(button("Download EPUB")).to_be_visible(timeout=30000)
            button("Adjust formatting").click()
            page.locator("input[value=apply_template]").check()
            page.locator("input[value=classic]").check()
            shot("epub-format")
            button("Continue").click()
            expect(page.locator("input[name=title]")).to_have_value(
                "The Harbour at Dawn"
            )
            page.locator("input[name=title]").fill("The Harbour Again")
            page.get_by_label("Chapter 2").uncheck()
            button("Continue").click()
            button("Convert to EPUB").click()
            expect(button("Download EPUB")).to_be_visible(timeout=30000)
            restyled = download("Download EPUB")
            assert qa()["design"] == "classic"
            with ZipFile(BytesIO(restyled)) as z:
                assert "Chapter 2" not in z.read("EPUB/nav.xhtml").decode()
                assert "The Harbour Again" in z.read("EPUB/content.opf").decode()
                assert "A bell rang out." in " ".join(
                    z.read(n).decode() for n in z.namelist() if n.endswith(".xhtml")
                )
            button("Delete files").click()
            expect(button("Select file")).to_be_enabled()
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
            chapters = page.locator(".chapters")
            expect(chapters.locator("input").first).to_be_checked()
            expect(chapters).to_contain_text("ONE")
            expect(page.get_by_text("Add a missed chapter")).to_have_count(0)
            cover = BytesIO()
            Image.new("RGB", (400, 600), "#1f4e5f").save(cover, "PNG")
            page.get_by_label("Cover image").set_input_files(
                {
                    "name": "cover.png",
                    "mimeType": "image/png",
                    "buffer": cover.getvalue(),
                }
            )
            expect(page.get_by_alt_text("New cover")).to_be_visible()
            shot("chapters")
            button("Remove cover").click()
            expect(page.get_by_alt_text("New cover")).to_have_count(0)
            page.get_by_label("Cover image").set_input_files(
                {
                    "name": "cover.png",
                    "mimeType": "image/png",
                    "buffer": cover.getvalue(),
                }
            )
            button("Continue").click()
            button("Convert to EPUB").click()
            expect(button("Download EPUB")).to_be_visible(timeout=30000)
            report = qa()
            assert report["sections"] == 5 and report["coverPage"]
            assert report["options"]["autoRepair"] is True
            assert report["elementCounts"]["dedication"] == 1
            assert report["wordLayout"]["manualBreaks"] == 4
            assert report["sha256"] == sha256(download("Download EPUB")).hexdigest()
            button("Delete files").click()
            expect(button("Select file")).to_be_enabled()

            # A locked file says so, and nothing internal shows.
            locked = PdfWriter()
            locked.add_blank_page(300, 400)
            locked.encrypt("synthetic")
            locked.write(folder / "locked.pdf")
            page.locator("#browse").set_input_files(folder / "locked.pdf")
            button("Continue").click()
            expect(page.locator("h1")).to_contain_text("read this file", timeout=20000)
            expect(page.locator("main")).to_contain_text("password protected")
            expect(page.locator("main")).not_to_contain_text("extracting")
            shot("locked")
            button("Choose another file").click()
            expect(button("Select file")).to_be_enabled()

            # Repeated headers are left out by default. Chapters can be corrected.
            headed = canvas(folder / "Headed.pdf")
            for i in range(5):
                headed.setFont("Helvetica", 8)
                headed.drawString(35, 535, "THE LONG TIDE")
                headed.drawString(200, 20, str(i + 1))
                if i in (0, 3):
                    headed.setFont("Helvetica-Bold", 22)
                    headed.drawString(35, 470, "Chapter 1" if not i else "Chapter 2")
                headed.setFont("Helvetica", 12)
                headed.drawString(35, 420, f"Mara walked past lamp {i + 1} and waited.")
                headed.showPage()
            headed.save()
            page.locator("#browse").set_input_files(folder / "Headed.pdf")
            page.get_by_label("Language of the text").select_option("en-GB")
            shot("language")
            button("Continue").click()
            expect(page.locator("h1")).to_contain_text("at a glance", timeout=60000)
            expect(page.locator("main")).to_contain_text("such as “THE LONG TIDE”")
            expect(page.locator(".facts dl")).to_contain_text("Chapters")
            shot("headers")
            button("Continue").click()
            page.locator("input[value=apply_template]").check()
            page.locator("input[value=classic]").check()
            button("Continue").click()
            expect(page.locator("select[name=language]")).to_have_value("en-GB")
            expect(page.locator("input[name=removeRunning]")).to_be_checked()
            page.locator("input[name=title]").fill("Long Tide: A Novel")
            page.get_by_label("Chapter 2").uncheck()
            shot("corrections")
            button("Continue").click()
            button("Convert to EPUB").click()
            expect(button("Download EPUB")).to_be_visible(timeout=60000)
            with page.expect_download() as event:
                button("Download EPUB").click()
            assert event.value.suggested_filename == "Long Tide A Novel.epub"
            with ZipFile(event.value.path()) as z:
                text = " ".join(
                    z.read(n).decode() for n in z.namelist() if n.endswith(".xhtml")
                )
                assert "THE LONG TIDE" not in text and "lamp 5" in text
                assert "Chapter 2" not in z.read("EPUB/nav.xhtml").decode()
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
                            "EPUB repair followed by a template",
                            "cover preview, removal and upload",
                            "plain-language refusal",
                            "running header removal and chapter correction",
                            "title-based file name",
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
