# Conversion routing

Detect actual file structure before selecting an adapter. Analysis returns supported mode and output combinations with reasons. Recheck eligibility on submission. The first pass gathers enough evidence to recommend a route. Build additional representations only on demand.

| Source | Primary path | Escalation or failure |
|---|---|---|
| DOC | Read legacy binary prose with Apache POI HWPF. Map supported records to temporary DOCX, then use the Word path. Never start an office application or contact printers. | Record normalization warnings. Text boxes move to the end with a warning. Footnotes and endnotes stop with a request for a DOCX copy. |
| DOCX | Read paragraphs, runs, styles, numbering and tables with python-docx. Resolve inheritance, relationships, notes, drawings and unsupported high-level structures with lxml. Produce Book JSON. | [Simplify](#simplified-word-features) rich features, keep their text and warn. Stop only when text cannot be read reliably. |
| Text PDF | Extract Docling word cells, coordinates and bitmap bounds. Check page sizes before rendering. Infer paragraphs, columns, headings and recurring page furniture. Rejoin line-end hyphens and paragraphs split across pages. Keep web links, underlines and ruled tables. Offer reviewed reflow or page preservation. | Keep an ambiguous page as one picture with a warning. Offer only fixed layout when about half the pages or more are ambiguous. Use Docling rendering for fixed pages and OCR crops. |
| Scanned or mixed PDF | Identify pages or regions without usable text. Use OCR for those regions on reflow. Merge by position without duplicating an existing text layer. | Flag uncertain recognition. Page rendering can bypass OCR for visual preservation with a searchable-text warning. |
| Complex PDF | Preserve verified geometric column order. When configured, compare the text sequence with local Docling Heron and report disagreement or incomplete review. Table reconstruction remains unqualified. Prefer fixed layout for highly positioned designs. | Escalate ambiguous regions only under [AI policy](AI-ENGINE.md). Never guess a reading order silently. |
| EPUB | Inspect container, package, manifest, spine, navigation, styling and resources. Validate before changes. | Keep the native route by default. Offer [templates](#restyled-epub) for reflowable input that can be read in full. Reject locked inputs. Report unrecoverable damage. |

Read Word pagination from stored file records only. Keep section settings and explicit boundary evidence on the baseline for [preset interpretation](FORMATTING-ENGINE.md#automatic-word-structure). Do not import the cached values of running headers or footers as body paragraphs. Warn before excluding margins.

## Three representations

1. **Reflowable** uses [Book JSON](BOOK-SCHEMA.md). Apply a template or map source styles. Emit semantic chapter XHTML, CSS, linked resources and navigation. Word uses this path unless a separately qualified layout renderer exists.
2. **Fixed layout** uses ordered pages with stable source IDs, width, height, coordinate units, positioned objects, stacking order and available text equivalents. Emit one viewport per page with matching geometry, pre-paginated package metadata, page order and navigation. Check clipping and scale. Do not apply paragraph templates.
3. **Native EPUB** retains the package graph, original version, layout, styles and IDs. Patch a working copy only for requested edits and verified repairs. Preserve formatting for reflowable input or preserve layout for fixed input. Do not rebuild through Book JSON unless the author chooses a template.

For new packages write the uncompressed mimetype entry first, container locator, OPF metadata, manifest, spine, navigation, XHTML, CSS, cover and referenced assets. Generate EPUB 3. Preserve native navigation conventions when repairing older packages.

### Restyled EPUB

[The EPUB reader](../backend/epub_source.py) turns a reflowable package into Book JSON when the author applies a template. The result is a new EPUB 3. The upload stays unchanged and Preserve formatting stays on the native route.

- Read the spine in order. Start a new section at a level 1 heading that the contents list names. Treat a paragraph that matches its contents label word for word as a heading.
- Keep text, emphasis (from tags and simple CSS rules), links, notes, lists, tables, captions, pictures, the cover, title, authors, language, publisher and ISBN. Restore the element roles that BookHiiv writes as class names.
- Drop the old fonts, colors and spacing, because the template replaces them.
- Warn before conversion when links lead nowhere, pictures act as links, or the contents page, printed page list, description, subjects or contributors would be left out.
- Compare every visible character of each page with the resulting blocks. Offer no template, and say why, for media, formulas, scripts, vector drawings, custom list numbering, picture-only books or any text mismatch. Fixed layout input stays on Preserve layout.

All paths converge at [QA](VALIDATION-REPAIR.md). Publish only checked EPUB files and their QA reports.

## Reviewed print PDF reflow

Omit verified blank print pages with a warning. Preserve dense first-page cover artwork, separated outlined title artwork and isolated closing rules as images. Review inferred cover and title alternatives. Keep other complex graphics on the fixed-layout path. Check recurring alternating headers and folios before opting into removal. Use recurring full line width only as evidence of paragraph boundaries in justified single-column prose. Retain raised ordinal suffixes in their original order. See [audited limits](OUTPUT-AUDIT.md).

Recognize a folio and title above an isolated thin top rule. Report omitted rules and require repeated evidence plus explicit removal for running text. Retain a large illustration below a short centered display heading with an image review warning. Check for additional text in those images during review. Keep Docling character normalization disabled. Where Docling still flattens quotation marks, restore glyphs only when surrounding text unambiguously identifies the original PDF character. Use the local PDF text layer for this check and retain Docling reading order.

### Publication details

Group adjacent aligned imprint lines into paragraphs with explicit line breaks. Separate the revision date and retain contact emphasis. Close a spurious gap after a www. prefix only when a domain follows. Recognize labeled ISBN rows followed by bracketed edition names and keep the number and edition together in each table row. Keep unclear rows as text. Preserve the PDF address, ordering copy, identifiers and revision date even when the editorial reference differs. Compare the resulting text and verify cell order separately.

## Simplified Word features

The [simplifier](../backend/word_simplify.py) works on a private copy before extraction. It accepts tracked insertions, omits deletions, comments and hidden text, unwraps content controls and saved field results, writes equations as plain text, and moves pictures and text boxes beside their paragraph. Each kind of change adds one changed_* warning, which the web app shows after analysis. Unconvertible drawings, linked pictures and unsupported picture formats are left out with a warning. Text is never dropped without one.

## PDF page text

Read the pages once, then [assemble](../backend/pdf/reflow.py) the book with and without repeated headers and page numbers. Both versions share block IDs. Removal is on by default in the web app when a header or page number clearly repeats, and stays an explicit option in the CLI. Report the page count and one example so the author can decide.

[Hyphen repair](../backend/pdf/hyphens.py) uses a local dictionary and the vocabulary of the book. Keep the hyphen when neither supports joining. Join paragraphs across pages only when the first ends without closing punctuation and both share a style. Treat a single empty box, rule or shaded background as decoration and warn. Borderless tables remain page pictures.

## Covers and accessibility

An uploaded cover becomes cover.xhtml, first in the reading order, unless a block already shows it. Every new package declares schema.org access modes, features, hazards and a summary. Claim alternative text only when every meaningful picture has it. Fixed pages declare visual access only.

Fixed layout starts lossless at 144 dpi. If the page pictures exceed 48 MB it retries as compressed pictures at 144, 108 and 96 dpi and warns. An explicit --fixed-dpi is never changed.
