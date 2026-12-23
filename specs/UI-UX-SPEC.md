# Single-page experience

Keep the workspace on /. Omit the header and favicon for now. Place the drop zone in the hero beneath a concise benefit statement. Replace it in place as work progresses. Below it show format compatibility, how it works, FAQ covering retention and limitations, then the GrailHiiv attribution. The privacy and terms entries were removed at the owner’s request. Add proper notices before any public launch.

## Six steps

Run structure analysis and safe repair on the server. Keep confidence, region counts, source paths and role names out of the author workflow. Explain material limitations in plain language.


Keep the BookHiiv format icons, dashed upload area, file limits, privacy notice and three feature descriptions. Apply Graphik, gray backgrounds, red actions and responsive spacing from the [merge tool reference](https://www.ilovepdf.com/merge_pdf) to the existing components. Keep one content width, left-aligned step headings and one filled red action per screen. End every step before Download with the same bar, with Back on the left and the next action on the right. Show expiry and Start over below the panel. Selecting a file opens the six-step panel with the filename, size and supported conversions. Continue starts the upload. Capabilities determine the actual formats and limit. Word accepts a replacement cover with a local preview. Extracted cover images are unavailable in this profile. Each route has one supported TOC policy and EPUB output. Upload progress is measured in bytes. Worker stages use an indeterminate progress indicator.

| Step | Visible information and actions |
|---|---|
| Upload | Drag or browse. List enabled extensions, size limit, privacy and deletion time before selection. Show filename, size, progress, remove and retry. Explain locked or unsupported files. For a PDF, offer the language of the text before analysis. |
| Analyze | Show the file type, available word, chapter, page and image counts, and one recommendation with a brief reason. Explain temporary DOC normalization. Say when repeated page headers or numbers were found, with an example. List features that were simplified under Worth checking. |
| Format | Ask “How would you like your eBook formatted?” Present Apply a template, Preserve formatting and Preserve layout with reflow or fixed-layout implications. Explain disabled choices. Show Classic, Modern and Elegant samples only for templates. Label the recommendation and allow override. EPUB input recommends Preserve formatting, which repairs the file without changing its design, and also offers templates when the whole book can be read. Book details are editable only with a template. |
| Configure | Prefill editable title, author and language for new books. Offer optional publisher, ISBN and supported cover upload. Choose the language by name. List detected chapters with a checkbox each. Leave likely misses out of the page. The API still offers them. When headers repeat, offer to leave them out, on by default. |
| Convert | Summarize selections and start explicitly. Stream progress, allow cancellation and reconnect to the same job. Block unsafe output with an actionable explanation. |
| Download | Show validation status, detected and repaired counts, unresolved warnings, chapter and image counts, size and expiry. Open the [paged reader](#paged-reader) with its table of contents. Offer the EPUB download, Adjust formatting, Delete files and Convert another. |

Keep the preview available before downloading. A blocking failure shows a plain-language cause and the next action, never an internal stage name. A failed conversion offers Change settings and keeps the analysis. Never display an old result as the current attempt. Start over clears local state and requests cleanup.

## Paged reader

Show the book one page at a time, like an e-reader. The page fits the visitor's own screen, so there is no width setting. Turn pages with the buttons, a tap or click (left edge goes back), a swipe or the arrow keys. Slide between pages unless the visitor prefers reduced motion. Keep vertical swipes scrolling the web page. Keep the reading place when the screen size changes. Continue into the next section after the last page and return to the last page of the previous one when going back. Show the position, using book pages for fixed layouts and pages in the section otherwise. Keep covers and fixed pages whole on one screen. Page counts depend on the screen and differ from a physical reader.

## Interaction requirements

Use the format icons as decoration. Show the enabled file types, limit and retention once in the drop zone. Show the chosen file's conversion path on selection and keep the features and FAQ on the landing screen. On phones, show the active step name, position and a six-part progress bar. Keep the full ordered list available to assistive technology.

If capabilities cannot load, provide a plain-language retry in place. Allow dismissal of invalid selection and expired session messages and return focus to file selection. Name the downloaded EPUB after the book title. Keep white text on red actions at a contrast of at least 4.5 to 1. Preserve actionable warnings and confirmation before destructive actions. Omit duplicate warning text, secondary template badges and all-zero QA findings summaries. Keep the QA report and extracted text comparison out of the page. Both stay available through the [API](API-SPEC.md).

Provide a keyboard alternative to dragging, visible focus, labeled fields, inline errors and an announced current step. Move focus to the new heading on step changes. Announce stage changes without reading every progress tick. Stack cards and controls on narrow screens. Preserve selections on Back. Confirm destructive reset while work is active. Show expiry even after reconnect. See [API](API-SPEC.md) for recovery behavior.
