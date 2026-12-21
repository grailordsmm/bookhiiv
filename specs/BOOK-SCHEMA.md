# Book JSON v1

This internal contract covers reflowable extraction only. Pydantic models must reject unknown versions, unknown fields, dangling references and invalid combinations before formatting. Keep the extracted instance immutable. Apply classification, metadata and design choices as overlays.

## Minimal valid example

```json
{
  "version": 1,
  "source": {"format": "docx", "id": "src1"},
  "metadata": {"title": "Tides", "author": "A. Lee", "language": "en"},
  "styles": {"s1": {"sourceName": "Heading 1", "alignment": "center", "sizePt": 24}},
  "sections": [
    {"id": "c1", "role": "chapter", "sourceRef": "word/document.xml#p1",
     "blocks": [
       {"id": "b1", "type": "heading", "level": 1, "style": "s1",
        "sourceRef": "word/document.xml#p1", "runs": [{"text": "One"}]},
       {"id": "b2", "type": "paragraph", "sourceRef": "word/document.xml#p2",
        "runs": [{"text": "A "}, {"text": "quiet", "marks": ["italic"]}, {"text": " sea."}]}
     ]}
  ],
  "assets": [],
  "toc": [{"label": "One", "target": "b1", "children": []}],
  "warnings": []
}
```

## Field rules

All root keys above are required. Arrays retain order. IDs are stable nonempty strings unique across sections, blocks and assets. Source references point to original paragraphs, page regions or story objects. Multiple objects may share provenance. Store normalized DOC references with a mapping back to the original job source.

| Record | Contract |
|---|---|
| source | id and format from doc, docx, pdf or idml. Optional pages with number, widthPt and heightPt for traced layout evidence. |
| metadata | title, author and language are strings or null at extraction. Optional publisher, ISBN as a string and coverAssetId. Resolve missing required details before generation. |
| styles | Map keyed by style ID. Optional sourceName, fontFamily, sizePt, alignment, indentPt, beforePt, afterPt, lineHeight as a ratio, and marks. Resolve inherited properties first. Missing means unspecified. Zero is explicit. |
| sections | Ordered records with id, sourceRef, role (front, part, chapter or back), blocks and optional nested sections after the blocks. |
| blocks | Require id, sourceRef and type. Optional style ID and bounds in page points. Heading requires level 1–6. Heading, paragraph, quote, verse, caption and note carry ordered runs. A sceneBreak may carry source runs or an assetId. |
| runs | Each holds literal text or an explicit break flag, exclusively. Optional marks from bold, italic, underline, smallCaps, superscript and subscript. Optional style, target for an internal ID, safe href for an external link or noteId for a note. Preserve spaces and Unicode. |
| compound blocks | A list has ordered boolean and items of block arrays. A table has rows of cells with blocks, positive rowSpan and colSpan and header boolean. An image has assetId and optional captionId. |
| assets | id, sourceRef, private storage key, mediaType, decorative flag and nullable alt text. Optional pixel dimensions. Do not embed external retrieval URLs. |
| toc and warnings | TOC nodes carry label, target and children. Warnings carry code, sourceRef and message. |

Validate positive dimensions, acyclic hierarchy, target types and resource existence. Never flatten an unknown object to empty text. Keep its source reference and require review if no faithful mapping exists. Compare serialized round trips for order, run boundaries, significant whitespace and links. Version breaking changes explicitly and retain fixtures for each supported version.
