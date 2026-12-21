"""Exercise the local IDML route and follow its generated navigation."""

import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from playwright.sync_api import sync_playwright

from backend.epub import convert
from backend.idml import extract_idml

from .idml_sample import sample, write


def main():
    folder = Path("out/idml/qualification")
    folder.mkdir(parents=True, exist_ok=True)
    src = folder / "coast.idml"
    parts = sample()
    write(src, parts)
    book, stats = extract_idml(src, language="en", title="Coast", author="Lee")
    reports = {}
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.getenv("CHROMIUM_PATH"))
        page = browser.new_page()
        page.route("http**", lambda route: route.abort())
        for mode in ("preserve", "classic"):
            with TemporaryDirectory() as temp:
                staging = Path(temp)
                dest = staging / (mode + ".epub")
                result = convert(book, mode, dest)
                assert result["checks"][-1]["passed"]
                with ZipFile(dest) as z:
                    for name in z.namelist():
                        if name.startswith("EPUB/"):
                            (staging / Path(name).name).write_bytes(z.read(name))
                for i, (title, body) in enumerate(
                    [
                        ("The Tide", "Mara & José walked home."),
                        ("The Crossing", "At dusk, we sailed home."),
                    ]
                ):
                    page.goto((staging / "nav.xhtml").as_uri())
                    links = page.locator("nav a")
                    assert links.count() == 2
                    links.nth(i).click()
                    assert page.locator("h1:target").inner_text() == title
                    assert page.locator("p.paragraph").inner_text() == body
                    assert page.locator("em").inner_text() == "home."
                    if i == 0:
                        image = page.locator("img")
                        image.evaluate("el=>el.decode()")
                        assert (
                            staging / image.get_attribute("src")
                        ).read_bytes() == parts["Links/coast.png"]
                    for width in (768, 390):
                        page.set_viewport_size({"width": width, "height": 550})
                        assert page.evaluate(
                            "document.documentElement.scrollWidth <= innerWidth"
                        )
                    if i == 0:
                        page.screenshot(
                            path=str(folder / (mode + ".png")), full_page=True
                        )
                page.goto("about:blank")
                result.update(
                    analysis=stats,
                    layout="reflowable",
                    navigationLinksChecked=2,
                    imagesCompared=1,
                    viewportWidths=[768, 390],
                )
                reports[mode] = result
                (folder / dest.name).write_bytes(dest.read_bytes())
                print(mode, result["epubcheck"], len(result["checks"][-1]["messages"]))
        browser.close()
    (folder / "reports.json").write_text(json.dumps(reports, indent=2), encoding="utf8")


if __name__ == "__main__":
    main()
