# Product scope

An author or publisher visits one page, submits a manuscript, reviews its detected structure, chooses how to preserve or restyle it, and downloads a checked eBook with a report. Access is free and requires no registration. Sessions are temporary. Exclude installed clients, accounts, saved projects, permanent libraries, dashboards and manuscript rewriting.

## Delivery boundaries

| Scope | Required result |
|---|---|
| First working proof | Raw and styled DOCX through reflowable EPUB 3 with content comparison. Demonstrate all three designs and source style preservation. |
| Initial public target | Add legacy DOC, existing EPUB validation and safe repair, metadata, cover, navigation, preview, report, reconfiguration, deletion and anonymous abuse controls. Core conversion works without AI. |
| Extended routes | PDF reflow and fixed layout, OCR for scans, IDML and conditional AI assistance. Qualify each route independently. |
| Feasibility gates | Native INDD and KFX require separate working environments, rights review and compatible sample outputs. Keep disabled until proven. |

This release grouping is a development default based on the priorities in the discussion. Follow the [roadmap](ROADMAP.md) for engineering order. Start with one book per job. Batch upload remains a later option.

## Product invariants

- Recommend an eligible mode after inspection. Visitors decide. Smart Format is a recommendation within the three modes in [formatting](FORMATTING-ENGINE.md).
- Preserve the author's words, reading order and meaningful formatting. Explain reflow limitations before conversion. Surface uncertain decisions for review.
- Deliver EPUB as the primary file. Optional KFX depends on a checked EPUB and can fail independently. Avoid guarantees of retailer acceptance or exact appearance across readers.
- Expose only enabled capabilities and actual results. A user can change the design without uploading again during the session, delete files immediately or let them expire.
- A successful journey ends with an accessible preview, a downloadable artifact for each successful target and an accurate QA report. See [acceptance tests](TESTING.md).
