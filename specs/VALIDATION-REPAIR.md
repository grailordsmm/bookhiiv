# Quality gates and repair

Inventory the source before transformation. Keep expected content independent of generated markup. For native packages capture an initial EPUBCheck report before edits. For every candidate check the actual packaged bytes.

| Gate | Evidence and pass condition |
|---|---|
| Technical | EPUBCheck completes with zero errors or fatal findings. Verify container, manifest, spine, XHTML, CSS, navigation, media declarations and links. Record warnings. A validator crash is a failure. |
| Content | Compare ordered source and output text, chapter boundaries, scene breaks, images, captions, tables, note links and returns. No unexplained insertion, duplication, omission or reordering. |
| Formatting | Compare semantic marks, verse whitespace, block roles, heading levels and mapped styles against the chosen mode. Check image dimensions and table integrity. For fixed pages compare count, geometry, clipping and visual samples. |
| Compatibility | Check output profile, navigation, fonts and supported reader behaviors. Identify unsupported features without asserting store acceptance. |

Normalize only documented differences such as line endings and equivalent Unicode composition for comparison. Preserve the original strings. Separate generated navigation and approved metadata from manuscript text. Never collapse meaningful spaces. For OCR and image-only pages report verification limits and require review where the source cannot be checked reliably.

## Repair decisions

- Check a generated EPUB against Book JSON character by character, including marks, links, IDs, classes, file names and the exact stylesheet.
- Keep the DOCTYPE when a repair rewrites a file, and ignore it when comparing content.
- With autoRepair enabled, fix deterministic packaging, MIME declarations, missing manifest entries for known assets and uniquely resolvable references. Repair IDs only when every inbound target is known. Report each change.
- Apply unambiguous style repairs with evidence. Ask before changing uncertain style mapping, reading order, navigation hierarchy or anything that could affect content. Show proposed differences. Never remove content to clear an error.
- Work on a separate candidate. Development default is at most two repair passes. Stop earlier if findings repeat, no progress occurs, content changes unexpectedly or repair is disabled. Revalidate after every pass. Reject regressions.
- Send reviewable problems to configuration. Fail unrecoverable or still-invalid packages with a suggested corrective action. Keep the diagnostic report available to the session when safe.

The report records job revision, route, versions, selected options, source and output counts, each gate result, issue severity, code, file and line or object reference when known, repair history, unresolved differences, approvals and per-output outcome. Exclude manuscript excerpts and secrets.

## EPUB authoring target

Use the [EPUB 3.3 Recommendation](https://www.w3.org/TR/epub-33/) as the published baseline for generated books. Track the [EPUB 3.4 draft](https://www.w3.org/TR/epub-34/) and its [editor’s draft](https://w3c.github.io/epub-specs/epub34/authoring/). Both require the OPF package version value 3.0. Check the first uncompressed mimetype entry, container, identifier binding, title, language, modification time, resources, spine order, navigation and XHTML. Keep native EPUB repair version-preserving.

The 18 December 2026 Candidate Recommendation Draft classifies rendition:spread as outdated but conforming. The fixed PDF writer still uses none for single-page presentation. The reflow writer omits that property. Recheck draft changes before claiming 3.4 support. EPUBCheck and rendering samples provide separate evidence. Neither demonstrates complete 3.4 or accessibility conformance. Check meaningful image alternatives and actual reading systems independently.
