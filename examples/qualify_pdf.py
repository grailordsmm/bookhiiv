"""Generate checked local PDF examples and exercise their packaged XHTML."""

import json
import os
import time
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from playwright.sync_api import sync_playwright

from backend.epub import convert
from backend.pdf.fixed import fixed
from backend.pdf.reflow import extract_pdf

from .pdf_samples import generate


def main():
    folder = Path("out/pdf/qualification")
    folder.mkdir(parents=True, exist_ok=True)
    generate(folder)
    report = {}
    with TemporaryDirectory() as temp, sync_playwright() as pw:
        staging = Path(temp)
        browser = pw.chromium.launch(executable_path=os.getenv("CHROMIUM_PATH"))
        page = browser.new_page()
        page.route("http**", lambda route: route.abort())
        for name in ("novel", "scanned", "mixed", "columns", "illustrated"):
            src = folder / (name + ".pdf")
            dest = staging / (name + ".epub")
            start = time.perf_counter()
            if name == "illustrated":
                result = fixed(src, dest, language="en")
            else:
                book, stats = extract_pdf(
                    src, language="en", remove_running=name == "novel"
                )
                result = convert(book, "classic" if name == "novel" else "modern", dest)
                result.update(analysis=stats, layout="reflowable")
            result["conversionSeconds"] = round(time.perf_counter() - start, 2)
            assert result["checks"][-1]["passed"]
            with ZipFile(dest) as z:
                for key in z.namelist():
                    if key.startswith("EPUB/"):
                        target = staging / key.removeprefix("EPUB/")
                        target.parent.mkdir(exist_ok=True)
                        target.write_bytes(z.read(key))
            page.goto((staging / "nav.xhtml").as_uri())
            links = page.locator("nav a").count()
            assert links == {"illustrated": 2, "novel": 3}.get(name, 1)
            for i in range(links):
                page.goto((staging / "nav.xhtml").as_uri())
                page.locator("nav a").nth(i).click()
                if name == "illustrated":
                    w, h = [(840, 1120), (1120, 840)][i]
                    page.set_viewport_size({"width": w, "height": h})
                    page.locator("img").evaluate("img => img.decode()")
                    bounds = page.locator("img").bounding_box()
                    assert bounds == {"x": 0, "y": 0, "width": w, "height": h}
                else:
                    for width in (768, 390):
                        page.set_viewport_size({"width": width, "height": 500})
                        assert page.evaluate(
                            "document.documentElement.scrollWidth <= innerWidth"
                        )
                if i == 0:
                    page.screenshot(path=str(folder / (name + ".png")), full_page=True)
            result["navigationLinksChecked"] = links
            report[name] = result
            print(
                name,
                result["conversionSeconds"],
                result["bytes"],
                len(result["checks"][-1]["messages"]),
            )
            (folder / dest.name).write_bytes(dest.read_bytes())
        browser.close()
    (folder / "reports.json").write_text(json.dumps(report, indent=2), encoding="utf8")


if __name__ == "__main__":
    main()
