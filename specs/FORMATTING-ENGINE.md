# Formatting engine

Inspect style consistency, heading levels, font changes, indentation, whitespace, page geometry, columns, object anchors, repeated headers, folios, ornaments, tables and notes. Record evidence for each recommendation. Raw prose usually suits a template. Styled novels and poetry favor preserving formatting. Illustrated pages and magazines favor preserving layout. Suggest reviewed reflow for print novels.

## Exactly three modes

| API mode | Behavior |
|---|---|
| apply_template | Use the selected template for document design while retaining semantic structure and inline emphasis. Smart Format suggests one eligible template with a reason. Also open to [EPUB input](CONVERSION-PIPELINES.md#restyled-epub) that can be read in full. |
| preserve_formatting | Resolve source styles into semantic classes and reader-compatible CSS. Preserve native EPUB styles on the native path. |
| preserve_layout | Use verified page geometry or keep an existing fixed-layout package. Explain limited reflow and reader controls. |

Never infer permission to restyle from inconsistency. Apply explicit choices within compatibility constraints. Keep the original for comparison. Unsupported combinations return a reason and eligible alternatives.

## Template contract

Each backend/templates/{id}/ module supplies config.json, stylesheet.css and an approved preview.png. The shared lxml renderer escapes content and creates semantic XHTML. Version the module with its sample. Render only supplied matter. Never invent copyright text or duplicate chapter labels.

### Automatic Word structure

Recommend Preserve for consistently styled documents or at least two chapters with explicit page starts. Keep a standalone chapter number and following first-level heading in one spine item when no page boundary or content intervenes. Retain both blocks and link to the number. Presets style the pair separately and discourage breaks between them. Fill a standalone empty Contents page before the chapters with links while retaining populated contents. A name-like centered subtitle on an isolated two-line title page can supply an editable author suggestion. Role adjustments below are for explicit API clients.

[Review evidence](../backend/word_review.py) assigns qualitative confidence before edits. High covers explicit Word styles, native structures, cached contents and strong text markers. Medium reflects contextual evidence such as boundaries or ordinary prose. Low identifies ambiguous lines and weakly inferred roles. These labels describe rules, without statistical calibration or external model calls.

Apply approved substitutions on the presentation copy before rebuilding navigation. Changing one line of a number and title pair must dissolve the old combined label. Recombine compatible adjacent pairs, retain page boundaries, and recompute opening paragraphs following a correction. Keep native lists, tables, linked captions and notes fixed. Confirmed metadata remains independent of classifications. Preserve order, block IDs and every original run. Each export starts from the stored baseline.


Use the manuscript's most common font size weighted by text length, paragraph spacing, blank lines and alignment to interpret short lines. Treat manual breaks, inherited or direct page-break-before settings and new-page sections as boundaries. Coalesce adjacent breaks. Count saved layout wraps separately. Continuous sections and ordinary overflow do not start new chapters. Read section numbering changes as review evidence. Never calculate physical pages through a printer.

Keep recognized standalone title, copyright, dedication and epigraph pages in separate reading-order entries. Apply a preset to the detected roles. Preserve formatting keeps explicit breaks as CSS page breaks inside the original structure. Exclude separate print headers and footers with a warning. Leave out unsupported DOCX margins with the same warning.

Authors can correct chapter starts for every reflowable mode. [apply_outline](../backend/chapters.py) moves section and contents entries on a copy. Text, order and styling stay unchanged.

Run [Word structure detection](../backend/word_structure.py) locally on a copy for analysis and for each Word preset conversion. Preserve formatting skips this pass. Respect explicit styles, nested headings, links, lists, tables, images, notes and verse. Never add missing sections or change manuscript text. Compare ordered block IDs and runs against the untouched source before packaging.

Use metadata, adjacent title and author lines, legal notices, dedication phrases and credited quotations near the opening. Look for numbered markers, title lines, repeated heading patterns, nearby prose, alignment, type size and emphasis. Combine separate number and title lines into one navigation entry while retaining both source blocks. Recognize named introductory and closing sections. English wording rules are heuristic. Inspect the preview before accepting inferred boundaries.

### Fixed Word presets (version 3)

[The Word classifier](../backend/word_elements.py) combines explicit styles, stored objects, nearby text and page boundaries. The [inventory test](../tests/test_word_elements.py) checks 42 categories. Lists and tables have separate output classes within one category.

| Group | Supported elements |
|---|---|
| Front | Half title, book title, subtitle, author, publisher, copyright, ISBN, dedication, epigraph, existing contents, foreword, preface, introduction and prologue |
| Body | Part number, part title, chapter number, chapter title, chapter subtitle, section heading, subheading, opening paragraph, body paragraph, block quotation, dialogue, scene break, poetry and verse, image caption, lists and tables, footnotes |
| Back | Epilogue, afterword, acknowledgments, about the author, other books, appendix, glossary, references, bibliography, endnotes, index and author contact |

Look for a repeated isolated title before the complete title page, matched number and title pairs, shorter emphasized lines, verse line breaks, inset quotations and adjacent rows. Use native notes, lists and tables when available. A typed approximation receives presentation styling only. Preserve all runs. Recognize cached or typed contents entries and exclude them from generated chapter navigation. Leave printed page numbers intact and warn on imported cached fields.

Class names follow the element names, such as book-title, author-name, contents-title and scene-break. Each preset supplies a CSS rule for every category in [Classic](../backend/templates/classic/word.css), [Modern](../backend/templates/modern/word.css) and [Elegant](../backend/templates/elegant/word.css).

For DOC and DOCX, apply shared element rules in backend/templates/word.css followed by the chosen preset's word.css. Keep Preserve and PDF independent of these rules. Values below use em relative to the element's font size, with body size 1em. Font names are preferences with generic fallbacks. Reading systems can override typography.

| Property | Classic | Modern | Elegant |
|---|---|---|---|
| Preferred font | Georgia | Arial | Garamond |
| Book title | 2.2 centered | 2.4 left | 2.5 centered |
| Chapter title | 1.8 centered | 1.8 left | 2 centered small caps |
| Space above / below chapter title | 3 / 2 | 1 / 1 | 3.5 / 2 |
| Body alignment and line height | Justified 1.5 | Left 1.6 | Justified 1.5 |
| Consecutive prose indent / paragraph gap | 1.2 / 0 | 0 / 0.8 | 1.2 / 0 |
| Block quote | Inset | Inset with left rule | Inset italic |

Use flush opening paragraphs after headings and scene breaks. Keep original scene markers. Drop caps stay off. Map explicit Word paragraph styles such as Title, Subtitle, Author, Copyright, Dedication, Chapter Subtitle and Section Title to presentation classes. Existing Heading 1 chapter boundaries remain separate spine documents. Regenerate the sample PNGs from the synthetic Word qualification EPUBs when changing the presets.

Use relative units in reflow. Keep heading ranks, emphasis, links, superscripts, footnote returns, table structure, image-caption associations, scene breaks and intentional poetry whitespace. Suppress automatic prose indentation in verse. Never apply drop caps where they split a word in the reading order. Use approved fallback families if a font is unavailable or embedding rights are unclear. Report substitutions.

Map intentional paragraph spacing, alignment, indentation and line height separately from inline styles. Preserve left and right insets, text color, all caps and fixed line spacing. Use left alignment instead of justification on narrow screens. Remove print furniture only after confirming it is outside the manuscript flow. Flag uncertain cases. Page numbers, exact line wraps and absolute positioning cannot be promised in reflow. Changing templates must regenerate from the same baseline without stacking CSS or rerunning analysis.

## Print PDF openings

Group an isolated centered part or chapter label with its display title for navigation. Render the label on its own line in the same heading. Keep title-page text centered and avoid template indents in publication details. Preserve mode uses inferred spacing and available fallback fonts. See [output audit](OUTPUT-AUDIT.md).

For PDF reflow, reuse named styles by role, font family and relative size. Keep IDs for navigation and linked targets. Infer prose leading from repeated line spacing when enough samples exist. Allow unbroken text to wrap on small screens. Preserve retains scalable text and uses available reader fonts. Choose fixed layout for page geometry, print line endings and positioned artwork. Raster pages lose text selection and search.

### Preserve typography for print prose

Use the repeated prose measure and line spacing to infer a relative body size and leading. Keep the common spaced style flush with a 1.167em gap. Use compact spacing before closely following text and closing ornaments. A clearly inset first line with a return to the left margin supports a 1.5em indent. These are house style choices calibrated against two edited books. Readers can substitute fonts and adjust sizes.

Keep chapter numbers and titles in one heading with separate visual lines. Give illustrated openings, part headings and title pages their own spacing. Reduce large opening offsets on short viewports. Reflow same-font subtitle lines together above the byline. Refer to locally available font families and generic fallbacks. Do not extract or bundle fonts from editorial references.

### Embedded fonts in PDF Preserve

Inspect native PDF font resources with FontTools. Select by family, weight and slant using the text actually styled in each face. Check transformed case on part headings and subtitles. Treat labels and titles separately. Use one complete subset per face. Never join unrelated subsets by name alone. Keep reader fallbacks for missing glyphs, unsupported encodings, ambiguous permissions or damaged fonts.

Accept editable or installable embedding flags (8 or 0). Keep the original permission bits. For TrueType, omit mappings to empty outlines. For supported name-keyed Type 1C subsets, retain the original CFF program inside an OpenType wrapper with inferred metrics and a Unicode map. CID-only CFF reconstruction and recovery of missing kerning or shaping tables remain unsupported. A passing flag check cannot establish the publisher's full rights.

Write only accepted faces into the Preserve EPUB, with local CSS font rules and manifest entries. Verify the font inventory and bytes when reopening the package. Report each decision in fontFaces and retain fontFallbacks for families with unavailable faces. The sandboxed web preview uses local fallback fonts. Inspect the EPUB in a reading system with publisher fonts enabled.

## Generated files

The [markup plan](../backend/markup.py) names everything once. The writer and the checker both use it.

| Part | Rule |
|---|---|
| Section files | Name each after its content: title-page, dedication, chapter-1, epilogue. Use the printed chapter number when most chapters have one and none repeats, otherwise count. An unnumbered chapter beside numbered ones becomes section. |
| Other files | style.css, images/cover.png, images/image-1.png and fonts/name.otf. Fixed layout uses page-1.xhtml and images/page-1.png. |
| IDs | Write one only where a link or caption points, as note-1, noteref-1, heading-1, target-1 or caption-1. A link to the start of a section names the file alone. |
| Classes | Write a class only when the stylesheet has a rule for it. The return arrow keeps its class for readers and tests. Word Preserve classes come from the source style name, with -v2 and so on for variants. |
| Text | Join neighboring runs that look the same. Move formatting shared by a whole Word paragraph onto the paragraph. Keep spaces at the edge of bold or italic text outside its tags. Do not bold a Word heading twice. |
| Layout | Start with an XML declaration and, in XHTML, a DOCTYPE. Indent containers. Never add whitespace inside paragraphs, headings or other text, because it would show. |
| Stylesheet | [Remove rules](../backend/stylesheet.py) for classes the book lacks, join repeated selectors only when no rule between them could decide the same property, and print one declaration per line. |

Each change must leave the words, marks and appearance as they were. The one intended difference is that Word headings made bold in the source no longer use the heaviest face of the font.
