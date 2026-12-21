# Quality gates and repair

Inventory the source before transformation. Keep expected content independent of generated markup. For native packages capture an initial EPUBCheck report before edits. For every candidate check the actual packaged bytes.

| Gate | Evidence and pass condition |
|---|---|
| Technical | EPUBCheck completes with zero errors or fatal findings. Verify container, manifest, spine, XHTML, CSS, navigation, media declarations and links. Record warnings. A validator crash is a failure. |
| Content | Compare ordered source and output text, chapter boundaries, scene breaks, images, captions, tables, note links and returns. No unexplained insertion, duplication, omission or reordering. |
| Formatting | Compare semantic marks, verse whitespace, block roles, heading levels and mapped styles against the chosen mode. Check image dimensions and table integrity. For fixed pages compare count, geometry, clipping and visual samples. |
| Compatibility | Check output profile, navigation, fonts and supported reader behaviors. Verify KFX separately when enabled. Identify unsupported features without asserting store acceptance. |

Normalize only documented differences such as line endings and equivalent Unicode composition for comparison. Preserve the original strings. Separate generated navigation and approved metadata from manuscript text. Never collapse meaningful spaces. For OCR and image-only pages report verification limits and require review where the source cannot be checked reliably.

## Repair decisions

- With autoRepair enabled, fix deterministic packaging, MIME declarations, missing manifest entries for known assets and uniquely resolvable references. Repair IDs only when every inbound target is known. Report each change.
- Apply unambiguous style repairs with evidence. Ask before changing uncertain style mapping, reading order, navigation hierarchy or anything that could affect content. Show proposed differences. Never remove content to clear an error.
- Work on a separate candidate. Development default is at most two repair passes. Stop earlier if findings repeat, no progress occurs, content changes unexpectedly or repair is disabled. Revalidate after every pass. Reject regressions.
- Send reviewable problems to configuration. Fail unrecoverable or still-invalid packages with a suggested corrective action. Keep the diagnostic report available to the session when safe.

The report records job revision, route, versions, selected options, source and output counts, each gate result, issue severity, code, file and line or object reference when known, repair history, unresolved differences, approvals and per-output outcome. Report partial KFX failure without invalidating a passing EPUB. Exclude manuscript excerpts and secrets.
