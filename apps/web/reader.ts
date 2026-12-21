// This opaque-origin frame only receives the server's allowlisted rendition.
import ePub from "epubjs";
import JSZip from "jszip";
let sections: Element[] = [];
let book: ReturnType<typeof ePub> | undefined;
async function openPreview(html: string) {
  const doc = new DOMParser().parseFromString(html, "text/html");
  sections = Array.from(doc.querySelectorAll("section[data-spine]"));
  const labels = sections.map(
    (s, i) =>
      s.querySelector("h1,h2")?.textContent ||
      s.getAttribute("data-spine") ||
      "Section " + (i + 1),
  );
  parent.postMessage({ labels }, "*");
  const style = document.createElement("style");
  style.textContent = doc.querySelector("style")?.textContent || "";
  document.head.append(style);
  document.documentElement.lang = doc.documentElement.lang;
  document.body.replaceChildren(sections[0].cloneNode(true));
  const zip = new JSZip();
  zip.file("mimetype", "application/epub+zip");
  zip.file(
    "META-INF/container.xml",
    '<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container"><rootfiles><rootfile full-path="book.opf" media-type="application/oebps-package+xml"/></rootfiles></container>',
  );
  const manifest = sections.map((s, i) => {
    zip.file(
      i + ".xhtml",
      '<html xmlns="http://www.w3.org/1999/xhtml"><head><title>Preview</title></head><body>' +
        new XMLSerializer().serializeToString(s) +
        "</body></html>",
    );
    return (
      '<item id="s' +
      i +
      '" href="' +
      i +
      '.xhtml" media-type="application/xhtml+xml"/>'
    );
  });
  zip.file(
    "book.opf",
    '<package xmlns="http://www.idpf.org/2007/opf" version="3.0"><metadata xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:title>Preview</dc:title><dc:identifier>preview</dc:identifier></metadata><manifest>' +
      manifest.join("") +
      "</manifest><spine>" +
      sections.map((_, i) => '<itemref idref="s' + i + '"/>').join("") +
      "</spine></package>",
  );
  const loaded = ePub({ replacements: "none" });
  // The isolated document forbids base URLs and has no external resources.
  loaded.spine.hooks.content.clear();
  await loaded.open(await zip.generateAsync({ type: "arraybuffer" }), "binary");
  book = loaded;
  await display(current);
}
let current = 0;
async function display(index: number) {
  if (!sections[index]) return;
  current = index;
  if (book) {
    const section = book.section(index);
    await section.load(book.load.bind(book));
    if (index !== current) return;
    document.body.replaceChildren(
      section.document
        .querySelector("body")!
        .firstElementChild!.cloneNode(true),
    );
    document.body.dataset.reader = "epubjs";
  } else document.body.replaceChildren(sections[index].cloneNode(true));
  window.scrollTo(0, 0);
}
window.onmessage = (e) => {
  if (e.source !== parent || e.origin !== new URL(location.href).origin) return;
  if (e.data.html)
    openPreview(e.data.html).catch(() =>
      parent.postMessage({ fallback: true }, "*"),
    );
  else if (Number.isInteger(e.data.index)) void display(e.data.index);
};
