# Conversion routing

Detect actual file structure before selecting an adapter. Analysis returns supported mode and output combinations with reasons. Recheck eligibility on submission. The first pass gathers enough evidence to recommend a route. Build additional representations only on demand.

| Source | Primary path | Escalation or failure |
|---|---|---|
| DOC | Read legacy binary prose with Apache POI HWPF. Map supported records to temporary DOCX, then use the Word path. Never start an office application or contact printers. | Record normalization warnings. If conversion fails, request a DOCX export unless a tested alternative exists. |
| DOCX | Read paragraphs, runs, styles, numbering and tables with python-docx. Resolve inheritance, relationships, notes, drawings and unsupported high-level structures with lxml. Produce Book JSON. | Use Pandoc only for a demonstrated gap and compare against the inventory. Flag unresolved objects. |
| Text PDF | Extract spans, coordinates, images and page sizes. Infer paragraphs, columns, headings and recurring page furniture. Offer reviewed reflow or page preservation. | Stop for fixed layout or manual review when order is ambiguous. Docling is pending evaluation. |
| Scanned or mixed PDF | Identify pages or regions without usable text. Use OCR for those regions on reflow. Merge by position without duplicating an existing text layer. | Flag uncertain recognition. Page rendering can bypass OCR for visual preservation with a searchable-text warning. |
| Complex PDF | Combine geometry with local layout recognition for columns, captions and tables. Prefer fixed layout for highly positioned designs. | Escalate ambiguous regions only under [AI policy](AI-ENGINE.md). Never guess a reading order silently. |
| IDML | Inspect the package, parse stories, linked frames, spreads, styles and assets with restricted XML parsing. Follow story threading. | Use reflow for structured stories. Allow fixed layout only with verified geometry and resources. Report missing links or fonts. The [local reflow profile](QUALIFICATION.md#phase-9--idml-and-indd) orders story heads and independent images by spread, top and left. Validate reciprocal frame links and emit each complete story once. Never dereference external links. |
| INDD | Require an enabled Adobe-compatible worker. Export native reflowable or fixed EPUB according to design and selection. | Otherwise request IDML or exported EPUB. Never treat binary INDD as IDML. |
| EPUB | Inspect container, package, manifest, spine, navigation, styling and resources. Validate before changes. | Keep the native route. Reject locked inputs. Report unrecoverable damage. |

## Three representations

1. **Reflowable** uses [Book JSON](BOOK-SCHEMA.md). Apply a template or map source styles. Emit semantic chapter XHTML, CSS, linked resources and navigation. Word uses this path unless a separately qualified layout renderer exists.
2. **Fixed layout** uses ordered pages with stable source IDs, width, height, coordinate units, positioned objects, stacking order and available text equivalents. Emit one viewport per page with matching geometry, pre-paginated package metadata, page order and navigation. Check clipping and scale. Do not apply paragraph templates.
3. **Native EPUB** retains the package graph, original version, layout, styles and IDs. Patch a working copy only for requested edits and verified repairs. Preserve formatting for reflowable input or preserve layout for fixed input. Do not rebuild through Book JSON.

For new packages write the uncompressed mimetype entry first, container locator, OPF metadata, manifest, spine, navigation, XHTML, CSS, cover and referenced assets. Generate EPUB 3. Preserve native navigation conventions when repairing older packages.

All paths converge at [QA](VALIDATION-REPAIR.md). Only a passing EPUB may enter an enabled KFX worker. Check the exact source layout against its tested compatibility matrix. Verify the resulting file independently. If this fails, retain EPUB and report partial success.

The optional [local KFX profile](QUALIFICATION.md#phase-10--kfx) binds a generated EPUB to its QA result by SHA-256. Inspect the actual spine, navigation, language, resources and markup before launching the generator on a temporary copy. Decode the candidate in a second process, compare its inventory, then publish without replacing any existing destination. Only the checked EPUB survives an unsupported profile, missing worker, timeout or mismatched decode.
