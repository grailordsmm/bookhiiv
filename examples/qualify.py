"""Repeatable synthetic qualification. Run with python -m examples.qualify."""

import json
import os
import tempfile
import time
import tracemalloc
from pathlib import Path
from zipfile import ZipFile

from docx import Document
from ebooklib import epub
from playwright.sync_api import sync_playwright

from backend.epub import build, compare, convert
from backend.word import extract


def benchmark(folder):
    d = Document()
    d.core_properties.title = "Harbour"
    d.core_properties.author = "Test"
    for chapter in range(25):
        d.add_heading(f"Chapter {chapter + 1}", 1)
        for _ in range(40):
            d.add_paragraph("Wind off the water. " * 10)
    d.save(folder / "large.docx")
    tracemalloc.start()
    start = time.perf_counter()
    book = extract(folder / "large.docx", language="en")
    dest = folder / "large.epub"
    build(book, "modern", dest)
    compare(book, dest, "modern")
    seconds = time.perf_counter() - start
    peak = tracemalloc.get_traced_memory()[1]
    tracemalloc.stop()
    return {
        "paragraphs": 1000,
        "chapters": 25,
        "elapsed": round(seconds, 2),
        "pythonPeakBytes": peak,
        "size": dest.stat().st_size,
    }


def main():
    root = Path("out/qualification")
    root.mkdir(exist_ok=True, parents=True)
    book = extract(Path("out/sample.docx"), language="en")
    results = {}
    with tempfile.TemporaryDirectory() as temp, sync_playwright() as pw:
        folder = Path(temp)
        results["large"] = benchmark(folder)
        browser = pw.chromium.launch(executable_path=os.getenv("CHROMIUM_PATH"))
        page = browser.new_page(viewport={"width": 420, "height": 560})
        page.route("http**", lambda route: route.abort())
        for mode in ("classic", "modern", "elegant", "preserve"):
            dest = folder / (mode + ".epub")
            start = time.perf_counter()
            report = convert(book, mode, dest)
            elapsed = time.perf_counter() - start
            parsed = epub.read_epub(str(dest))
            assert [item.title for item in parsed.toc] == [n.label for n in book.toc]
            assert len(parsed.spine) == 2
            with ZipFile(dest) as z:
                for file in ("style.css", "chapter-1.xhtml", "chapter-2.xhtml", "nav.xhtml"):
                    (folder / file).write_bytes(z.read("EPUB/" + file))
            page.goto((folder / "nav.xhtml").as_uri())
            page.locator("a").first.click()
            assert page.locator("h1").inner_text() == book.toc[0].label
            assert page.locator("em").inner_text() == "half past September"
            for width in (390, 768):
                page.set_viewport_size({"width": width, "height": 520})
                assert page.evaluate(
                    "document.documentElement.scrollWidth <= innerWidth"
                )
            page.set_viewport_size({"width": 420, "height": 500})
            page.screenshot(path=str(root / (mode + ".png")), full_page=True)
            page.goto((folder / "nav.xhtml").as_uri())
            page.locator("a").last.click()
            assert page.locator("h1").inner_text() == book.toc[-1].label
            results[mode] = {
                "seconds": round(elapsed, 2),
                "check": report["checks"][-1],
                "reader": "EbookLib spine and TOC, Chromium XHTML and CSS",
            }
            (root / (mode + ".epub")).write_bytes(dest.read_bytes())
        browser.close()
    (root / "metrics.json").write_text(json.dumps(results, indent=2))
    print(results)


if __name__ == "__main__":
    main()
