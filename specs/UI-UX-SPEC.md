# Single-page experience

Keep the workspace on /. Omit the header and favicon for now. Place the drop zone in the hero beneath a concise benefit statement. Replace it in place as work progresses. Below it show format compatibility, how it works, FAQ covering retention and limitations, then privacy, terms and GrailHiiv attribution.

## Six steps

Keep the BookHiiv format icons, dashed upload area, file limits, privacy notice and three feature descriptions. Apply Graphik, gray backgrounds, red actions and responsive spacing from the [merge tool reference](https://www.ilovepdf.com/merge_pdf) to the existing components. Selecting a file opens the six-step panel with the filename, size and supported conversions. Continue starts the upload. Capabilities determine the actual formats and limit. Word accepts a replacement cover with a local preview. Extracted cover images are unavailable in this profile. Each route has one supported TOC policy and EPUB output. Upload progress is measured in bytes. Worker stages use an indeterminate progress indicator.

| Step | Visible information and actions |
|---|---|
| Upload | Drag or browse. List enabled extensions, size limit, privacy and deletion time before selection. Show filename, size, progress, remove and retry. Explain locked or unsupported files. |
| Analyze | Start on upload success. Show real stages, source type, styling consistency, counts for words, chapters and images, TOC, detected layout, scan status, warnings and recommendation with reasons. Use “Unknown” for unavailable counts. |
| Format | Ask “How would you like your eBook formatted?” Present Apply a template, Preserve formatting and Preserve layout with reflow or fixed-layout implications. Explain disabled choices. Show Classic, Modern and Elegant samples only for templates. Label the recommendation and allow override. Native EPUB repair retains the original layout. |
| Configure | Prefill editable title, author and language. Offer publisher, ISBN, extracted cover preview or replacement, automatic or existing TOC where supported, safe repair on by default, EPUB and eligible KFX or both. Explain that KFX builds from EPUB. Resolve flagged choices here with source context. |
| Convert | Summarize selections, then start explicitly. Stream the current stage and measured progress. Offer cancel. Reconnect to the same job. On review, return to the affected control with previous selections intact. |
| Download | Show validation status, detected and repaired counts, unresolved warnings, chapter and image counts, size and expiry. Open isolated epub.js preview with TOC, narrow and wide views and source comparison where feasible. Offer separate file and report downloads, Adjust formatting, Delete files and Convert another. |

Keep the preview available before downloading. Show optional output failure alongside the successful EPUB. A blocking failure shows the failed stage, plain-language cause, available report and next action. Never display an old result as the current attempt. Start over clears local state and requests cleanup.

## Interaction requirements

Use the format icons as decoration. Show the enabled file types, limit and retention once in the drop zone. Show the chosen file's conversion path on selection and keep the features and FAQ on the landing screen. On phones, show the active step name, position and a six-part progress bar. Keep the full ordered list available to assistive technology.

If capabilities cannot load, provide a plain-language retry in place. Allow dismissal of invalid selection and expired session messages and return focus to file selection. Preserve actionable warnings and confirmation before destructive actions. Omit duplicate warning text, secondary template badges and all-zero QA findings summaries. The full report remains downloadable.

Provide a keyboard alternative to dragging, visible focus, labeled fields, inline errors and an announced current step. Move focus to the new heading on step changes. Announce stage changes without reading every progress tick. Stack cards and controls on narrow screens. Preserve selections on Back. Confirm destructive reset while work is active. Show expiry even after reconnect. See [API](API-SPEC.md) for recovery behavior.
