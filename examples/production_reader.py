"""Open only the synthetic output produced by the qualification harness."""

import base64
import json
import os
from pathlib import Path

from ebooklib import epub
from lxml import etree
from playwright.sync_api import sync_playwright

MODULES = Path("apps/web/node_modules")
OPEN = """async data => {
 const bytes=Uint8Array.from(atob(data),c=>c.charCodeAt(0));
 const book=window.book=ePub({replacements:"base64"});
 await book.open(bytes.buffer,"binary");
 await book.ready;
 const toc=book.navigation.toc;
 const chapters=[];
 for (const item of toc) {
   const section=book.section(item.href);
   await section.load(book.load.bind(book));
   const doc=section.document;
   const anchor=item.href.split("#")[1];
   if(anchor && !doc.getElementById(anchor)) throw Error("Missing target");
   chapters.push({label:item.label.trim(),index:section.index,
     text:Array.from(doc.querySelectorAll("body > h1,body > p"),n=>n.textContent)});
 }
 const rendition=window.rendition=book.renderTo("reader",{width:innerWidth,height:innerHeight,spread:"none",flow:"scrolled-doc"});
 await rendition.display(toc[0].href);
 return chapters;
}"""
LAYOUT = """async last => {
 const r=window.rendition;
 if(last) await r.display(book.navigation.toc.at(-1).href);
 await new Promise(done=>setTimeout(done,180));
 const doc=r.getContents().at(-1).document;
 const nodes=Array.from(doc.querySelectorAll("body > h1,body > p"));
 const w=doc.documentElement.clientWidth;
 return {first:nodes[0].textContent,width:w,css:doc.styleSheets.length,
 visible:nodes.every(n=>n.getBoundingClientRect().height>0),
 fits:nodes.every(n=>n.scrollWidth<=n.clientWidth+1)};
}"""


def read(browser, case, folder):
    path = folder / (case.name + ".epub")
    expected = case.sections
    parsed = epub.read_epub(str(path))
    labels = [s[0] for s in expected]
    if [entry.title for entry in parsed.toc] != labels or len(parsed.spine) != len(
        expected
    ):
        raise ValueError(f"{case.name} TOC or spine mismatch")
    for (ident, _), lines in zip(parsed.spine, expected, strict=True):
        body = etree.fromstring(parsed.get_item_with_id(ident).content).find("{*}body")
        if ["".join(n.itertext()) for n in body] != lines:
            raise ValueError(f"{case.name} ordered text changed")
        if len(lines) > 1 and [n.text for n in body.findall(".//{*}em")] != [
            lines[1].split("key. ")[1]
        ]:
            raise ValueError(f"{case.name} emphasis changed")
    views = {}
    for width in (390, 768):
        page = browser.new_page(viewport={"width": width, "height": 620})
        try:
            page.route("**/*", lambda r: r.abort())
            page.set_content('<style>body{margin:0}</style><div id="reader"></div>')
            for script in ("jszip/dist/jszip.min.js", "epubjs/dist/epub.min.js"):
                page.add_script_tag(path=MODULES / script)
            chapters = page.evaluate(OPEN, base64.b64encode(path.read_bytes()).decode())
            if chapters != [
                {"label": s[0], "index": i, "text": s} for i, s in enumerate(expected)
            ]:
                raise ValueError(f"{case.name} EPUB.js navigation or text mismatch")
            first = page.evaluate(LAYOUT, False)
            page.screenshot(path=folder / f"{case.name}-{width}.png")
            last = page.evaluate(LAYOUT, True)
            for layout, label in [(first, labels[0]), (last, labels[-1])]:
                if (
                    layout["first"] != label
                    or not layout["visible"]
                    or not layout["fits"]
                    or layout["width"] <= 0
                    or len(expected) > 1
                    and not layout["css"]
                ):
                    raise ValueError(f"{case.name} layout {layout}")
            views[width] = {"first": first, "last": last}
        finally:
            page.close()
    return {
        "sections": len(expected),
        "blocks": sum(map(len, expected)),
        "views": views,
    }


def review(folder, cases):
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.getenv("CHROMIUM_PATH"))
        try:
            return {
                "chromium": browser.version,
                "epubjs": json.loads((MODULES / "epubjs/package.json").read_text())[
                    "version"
                ],
                "checks": {case.name: read(browser, case, folder) for case in cases},
            }
        finally:
            browser.close()
