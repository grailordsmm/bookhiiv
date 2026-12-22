"""Optional offline Docling layout review. Never replace manuscript text."""

from functools import lru_cache
from io import BytesIO
from pathlib import Path


@lru_cache(maxsize=1)
def converter(folder):
    from docling.datamodel.base_models import InputFormat
    from docling.datamodel.pipeline_options import PdfPipelineOptions
    from docling.document_converter import DocumentConverter, PdfFormatOption

    artifacts = Path(folder).resolve()
    if not (artifacts / "docling-project--docling-layout-heron").is_dir():
        raise ValueError("Missing local Docling Heron model")
    options = PdfPipelineOptions(
        artifacts_path=artifacts,
        do_ocr=False,
        do_table_structure=False,
        enable_remote_services=False,
    )
    return DocumentConverter(
        format_options={InputFormat.PDF: PdfFormatOption(pipeline_options=options)}
    )


def check_order(raw, number, ordered, folder):
    from docling.datamodel.base_models import ConversionStatus, DocumentStream

    result = converter(folder).convert(
        DocumentStream(name="source.pdf", stream=BytesIO(raw)),
        page_range=(number, number),
        raises_on_error=False,
    )
    if result.status != ConversionStatus.SUCCESS:
        return "incomplete"
    proposed = "".join(
        getattr(item, "text", "") for item, _ in result.document.iterate_items()
    )
    retained = "".join(line.text for line in ordered)
    return (
        "match"
        if "".join(proposed.split()) == "".join(retained.split())
        else "disagreement"
    )
