"""Create an original short prose fixture for manual reader checks."""

from pathlib import Path

from docx import Document
from docx.shared import Pt

doc = Document()
doc.core_properties.title = "The Tide Clock"
doc.core_properties.author = "BookHiiv Samples"
doc.add_heading("Chapter One — The Window", 1)
doc.add_paragraph(
    "Each morning at six, Mara opened the little round window in the clock tower and waited for the sea to tell her the time."
)
p = doc.add_paragraph("On Tuesday it said ")
p.add_run("half past September").italic = True
p.add_run(". She checked the brass dial twice.")
p.paragraph_format.first_line_indent = Pt(24)
doc.add_paragraph("* * *")
doc.add_paragraph("By noon, every calendar in the village had lost a page.")
doc.add_heading("Chapter Two — The Ferry", 1)
doc.add_paragraph(
    "The ferryman had found the missing pages. He laid them out to dry on the deck, holding down each corner with a shell."
)
p = doc.add_paragraph("“Here,” he said. “I saved your birthday.”")
p.paragraph_format.first_line_indent = Pt(24)
out = Path("out")
out.mkdir(exist_ok=True)
with (out / "sample.docx").open("xb") as stream:
    doc.save(stream)
