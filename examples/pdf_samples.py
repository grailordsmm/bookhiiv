"""Synthetic PDF corpus with known text, geometry, OCR and reading order."""

from io import BytesIO
from pathlib import Path

import pypdfium2 as pdfium
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen.canvas import Canvas


def canvas(path):
    c = Canvas(str(path), pagesize=(420, 560))
    c.setTitle("The Sounding Line")
    c.setAuthor("BookHiiv Samples")
    return c


def raster(lines, width=420, height=560):
    buf = BytesIO()
    c = Canvas(buf, pagesize=(width, height))
    c.setFont("Helvetica", 17)
    for i, line in enumerate(lines):
        c.drawString(25, height - 50 - i * 31, line)
    c.save()
    with pdfium.PdfDocument(buf.getvalue()) as pdf:
        return ImageReader(pdf[0].render(scale=3).to_pil().copy())


def generate(folder):
    folder.mkdir(parents=True, exist_ok=True)
    c = canvas(folder / "novel.pdf")
    for i, name in enumerate(["North", "South", "West"], 1):
        c.setFont("Helvetica", 9)
        c.drawCentredString(210, 536, "THE SOUNDING LINE")
        c.drawCentredString(210, 18, str(i))
        c.setFont("Times-Bold", 22)
        c.drawString(40, 455, f"Chapter {i} - {name}")
        c.setFont("Times-Roman", 14)
        c.drawString(40, 402, "At first light the keeper opened the")
        c.drawString(40, 383, "door and listened to the sea.")
        c.drawString(40, 335, "The bell rang twice.")
        c.setFont("Times-Italic", 14)
        c.drawString(40, 290, "Listen.")
        c.showPage()
    c.save()
    c = canvas(folder / "scanned.pdf")
    c.drawImage(raster(["The tide is rising.", "A boat comes home."]), 0, 0, 420, 560)
    c.showPage()
    c.save()
    c = canvas(folder / "mixed.pdf")
    c.drawString(35, 440, "First page has real text.")
    c.showPage()
    c.drawImage(raster(["The tide is rising.", "A boat comes home."]), 0, 0, 420, 560)
    c.showPage()
    c.drawString(35, 470, "Native heading above a scanned region.")
    c.drawImage(raster(["The lamp burns bright."], 350, 148), 35, 240, 350, 148)
    c.drawString(35, 180, "End of the log.")
    c.showPage()
    c.save()
    c = canvas(folder / "columns.pdf")
    for i, word in enumerate(["one", "two", "three"]):
        c.drawString(32, 460 - 18 * i, "Left passage " + word + ".")
        c.drawString(235, 460 - 18 * i, "Right passage " + word + ".")
    c.save()
    c = canvas(folder / "illustrated.pdf")
    for i, (w, h) in enumerate([(420, 560), (560, 420)]):
        c.setPageSize((w, h))
        c.setFillColorRGB(0.04, 0.17, 0.23)
        c.rect(0, 0, w, h, fill=1, stroke=0)
        c.setFillColorRGB(0.99, 0.72, 0.34)
        c.circle(w * 0.67, h * 0.6, 72, fill=1, stroke=0)
        c.setFillColorRGB(0.18, 0.57, 0.6)
        c.rect(0, 0, w, h * 0.48, fill=1, stroke=0)
        c.setFillColorRGB(1, 0.96, 0.88)
        c.setFont("Times-Bold", 29)
        c.drawString(34, h - 67, ["The Sounding Line", "Crossing the Bay"][i])
        c.setFont("Helvetica", 14)
        c.drawString(34, 35, ["01   /   Dawn", "02   /   At sea"][i])
        c.showPage()
    c.save()


if __name__ == "__main__":
    generate(Path("out/pdf"))
