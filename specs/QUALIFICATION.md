# Local conversion qualification · 2026-12-21

The scope is trusted local manuscript conversion and repair. This milestone makes no claim about production capacity, retailer acceptance or exact appearance on physical devices.

| Phase | Evidence |
|---|---|
| 0 | [Pinned Python environment](../requirements.txt), [POI lock](../tools/poi.json), engine comparison and benchmark below |
| 1 | [Book JSON](../backend/model.py) enforces version, block shapes, ordered hierarchy, dimensions, style and resource references. Image bytes remain private sidecars. Book.restore checks their hashes. |
| 2 | [Word adapter](../backend/word.py) and [Java DOC reader](../tools/ReadDoc.java) checked against independently written text, order, mark and chapter expectations for raw and styled Word files. Both binary fixtures use the same two paragraphs as their DOCX equivalents. |
| 3 | User approved [Classic](../backend/templates/classic/preview.png), [Modern](../backend/templates/modern/preview.png) and [Elegant](../backend/templates/elegant/preview.png). Recommendations use local structure rules. |
| 4 | [Rich fixture](../tests/test_phases.py) covers verse spaces, line breaks, styled links, notes and returns, image and caption, table cells, heading hierarchy, multilingual text, quotes and lists. [Prose tests](../tests/test_engine.py) reject altered text or missing emphasis. |
| 5 | [Builder](../backend/epub.py) emits EPUB 3. EPUBCheck 5.4.0 passed for all three templates and preserve. Independent TOC and spine parse plus link clicks in Chromium at 390 and 768 px checked the sample. |
| 6 | [Repair tests](../tests/test_phases.py) exercise native EPUB 2 NCX and EPUB 3 navigation, missing mimetype, incorrect media type and missing image declaration. Clean copies retain identical bytes. Unresolved links block publication. |
| 7 | [Word interpretation](#phase-7--word-interpretation) evaluated on English fixtures. |
| 8 | [PDF](#phase-8--pdf) evaluated separately for reflow and fixed pages. |

## Engine and license decisions

- Keep the custom lxml and zipfile builder. EbookLib 0.21 read the two spine entries and two TOC links on every design. Its default read/write round trip changed chapter XHTML on all four. Rechecking the rewritten Classic file produced OPF-049 and RSC-005 errors and RSC-017 warning. This experiment applies only to that round trip. Use EbookLib (AGPL-3.0-or-later) only in optional QA.
- User selected [Apache POI](https://poi.apache.org/legal.html) 6.0.1 (Apache-2.0) for legacy binary Word import. The Java reader uses HWPF directly. No LibreOffice launch, desktop automation or printer lookup. Keep third-party NOTICE files with any distributed components.
- Python package metadata identifies python-docx and Pydantic as MIT, lxml as BSD-3-Clause and Pillow as MIT-CMU. Use [EPUBCheck](https://github.com/w3c/epubcheck) as a separately installed BSD-3-Clause tool. Retain its bundled third-party notices. These are development dependency decisions. Review the exact Java distribution, transitive notices, container and hosting obligations before public deployment.

## Measured behavior

[Qualification runner](../examples/qualify.py) generated 25 chapters and 1,000 paragraphs. Extraction, EPUB building and comparison took 1.30 seconds with 3,481,919 peak Python-traced bytes after caching repeated style lookups. The first measurement took 24.83 seconds. The benchmark excludes Java, browser, OS and other native allocations. Small approved samples took 4.68–5.83 seconds each including validation while tests ran concurrently. These single-host observations are not service thresholds.

## Supported boundaries

- DOC supports binary Word 97–2003 prose, links, lists, tables, pictures and tracked changes. Request DOCX for footnotes, endnotes or protected files. The two synthetic DOC fixtures were generated before switching adapters. Tests only read them.
- DOCX supports ordinary text, simple lists and tables, standalone inline images and common note and link structures. Floating pictures, merged cells, nested numbering, revisions, equations and text boxes convert to simpler forms with a warning. Review them in the preview. Long or ambiguous chapter titles can require correction. Font requests use reader fallbacks. No font embedding or guarantee of print fidelity.
- Native repair supports one unencrypted, unsigned rendition. Repair uniquely matched navigation case, recognized media declarations, referenced image registration and mimetype packaging. Never infer missing prose, spine order or ambiguous link destinations. Unsupported problems require review.
- The local CLI and tests do not implement the public API, device certification or upload sandbox. Keep those gates separate.

## Phase 7 · Word interpretation

[Reproduce the evaluation](../examples/ai_proof.py) with python -m examples.ai_proof. Each synthetic set contains six chapter markers and six distractors with contrasting typography, separated by body prose. The English local threshold of 0.94 falls above the highest chapter score on calibration distractors (0.88735) and below the lowest true chapter score (0.94216). The evaluation uses distinct strings with similar layouts. The test measures applied structural changes after evidence checks.

| Set | Existing parser | Local with explicit heading application | Incorrect promotions |
|---|---|---|---|
| Calibration | 0 of 6 | 6 of 6 | 0 |
| Held-out examples | 0 of 6 | 6 of 6 | 0 |

The assisted EPUB passed EPUBCheck 5.4.0 with no messages. This small controlled fixture does not establish real-world accuracy. [AI tests](../tests/test_ai.py) exercise consent, sample minimization, output validation, duplicate markers, cache reuse, timeout, cost controls and unchanged content. No live provider calls were made. External model quality, real billing, user consent UI and production isolation remain unverified.

## Phase 8 · PDF

**Docling migration.** The timings and visual review below describe the previous engine. The current fixed-page tests compare decoded PNGs to Docling renders. In a separate offline run on the synthetic novel and columns PDFs, Docling 2.159.1 with Heron recognized all three chapter headings but interleaved the first two rows of the columns fixture. The optional review reported disagreement and retained the geometry-based sequence. This comparison does not qualify arbitrary reading order, tables or real manuscripts.

On 2026-12-21 the [qualification runner](../examples/qualify_pdf.py) generated five synthetic books. All passed EPUBCheck 5.4.0 with zero messages. Chromium followed all eight navigation links. Timings include validation and represent one local run per file.

| Input | Output | Seconds | Checked |
|---|---|---:|---|
| Novel | Reflow | 4.87 | Three chapter destinations, recurring margins and inline emphasis |
| Scan | Reflow | 5.43 | English text recognized from a page image |
| Mixed | Reflow | 5.16 | Native text, a scanned page and a scanned region beside native content. Twelve OCR words recovered on pages 2 and 3 |
| Columns | Reflow | 4.56 | Left column followed by right column |
| Illustrated | Fixed | 4.88 | Portrait 840 × 1120 and landscape 1120 × 840 CSS pixels |

Reflow stayed within 390 and 768 px viewports. Fixed pages filled their declared viewports. [PDF tests](../tests/test_pdf.py) originally compared decoded images against PDFium renders for illustrated and mixed PDFs. They also verify that fixed layout skips OCR and check complete and partial scan text layers for duplication. See the [setup and commands](../README.md#pdf-to-epub-3). Regeneration writes PDFs, EPUBs, screenshots and reports.json under out/pdf/qualification.

### Limits

- Only trusted, unlocked PDFs up to 50 MB and 1,000 pages are accepted. Rendering has additional size limits. The tested profile is English, left to right, with simple prose or clearly separated columns. These examples cannot establish accuracy for arbitrary scans or reading orders.
- [Reflow](../backend/pdf/reflow.py) keeps suspected running matter by default in the CLI. The web app removes it by default when it repeats. Review all inferred structure. An ambiguous page becomes a picture. A document with many such pages offers fixed output only.
- Pages without native words and image regions covering at least 12% of a page are OCR candidates. Existing words are masked on overlapping full-page scans. Small scans amid text can remain images, and OCR can omit artwork or misread words. Check every OCR region against the source, especially reported locations scoring below 80. Supply alternate local language data through BOOKHIIV_TESSDATA. Only English data was tested.
- [Fixed layout](../backend/pdf/fixed.py) embeds one image per page, a PNG at two pixels per PDF point unless the size limit requires compression. It preserves appearance at that resolution and loses searchable text, links and semantic reading order. Verify accessibility and reader compatibility before distribution.

## Phase 9 (retired)

The earlier IDML prototype was removed. Historical results below predate this change. Both IDML and INDD are unsupported.

## Phase 11 — Backend orchestration

On 2026-12-21 the local backend passed 14 service tests in a full run of 124 passing tests with no skips. Ruff checks on backend, tests, examples and tools passed. Formatting checks on the affected Python files and pip dependency checks passed. [Setup and reproduction](../README.md#local-backend) use a disposable Redis 8.12.2 instance on loopback, Python 3.12 and EPUBCheck 5.4.0.

| Check | Observed result |
|---|---|
| Anonymous API | Exercised all 14 endpoint patterns. The DOCX journey covered a cover upload, idempotent submission, two design revisions on the same baseline, scoped tickets, preview, download and repeat deletion. |
| Routes | DOC, DOCX, IDML and native EPUB ran on the standard queue. PDF analysis and fixed output ran on the heavy queue. A native package missing its mimetype returned to review with repair off, then passed after approved repair. |
| Events | Captured live events and resumed by sequence. The separate HTTPS run observed uploaded, validating, extracting, analyzing, awaiting_configuration, formatting, generating, validating_epub, quality_checking and ready in order. |
| Cancellation and recovery | Removed queued work, cancelled a running conversion during EPUBCheck, killed the supervisor, simulated an elapsed lease and retried from the saved baseline. Duplicate deliveries could not publish. A lost queue delivery was restored after advancing its queue age. |
| Expiry and privacy | Advanced the stored deadline during active work. The owner received 410 and the attempt was purged. Tested cross-session denial, stale ticket rejection, damaged checkpoint rejection, preview filtering and orphan cleanup after removing the Redis job record. |
| Transport | The [HTTPS run](../examples/qualify_jobs.py) used a temporary certificate, Uvicorn, RQ and Redis. The 1,961-byte EPUB passed EPUBCheck without messages. Its download hash matched the report. Session deletion left no job files. Regeneration writes out/jobs-qualification/report.json. |

The local profile accepts trusted samples with explicit development admission. It does not provide a public Turnstile gate, OS-level isolation, a production reverse proxy or deployment approval. External AI remains disabled. Both local and staging conversions produce EPUB only. Native preview omits source CSS and active content. The tests exercised forced deadline and lease expiry without waiting an hour. They do not establish load capacity, hardware reader compatibility or the browser journey.

## Phase 12 — Frontend

On 2026-12-21 the [Playwright exercise](../examples/qualify_web.py) passed on Windows with Chromium 159.0.8154.6, the Next.js static build, loopback HTTPS, Redis, RQ and a synthetic two-chapter DOCX. The separate interactive localhost service also passed upload, analysis and reset in Chromium.

| Check | Observed result |
|---|---|
| Responsive journey | Captured the landing page and all six steps at 390 × 844 and 1440 × 900 without horizontal overflow. Checked INDD guidance, keyboard file selection, drag and drop, disabled fixed layout and retained edits on Back. |
| Recovery | Restored a conversion on reload. Forced the event stream offline for the adjustment and finished via polling. Navigated by keyboard on the narrow viewport, cancelled, retried and downloaded the result. |
| Reader and downloads | Opened both chapters in sandboxed epub.js, toggled width and compared extracted text. Modern and Elegant EPUB bytes matched their respective revision 1 and 2 QA report hashes without a second upload. |
| Retention | Verified deletion and cleanup after shortening a second session's deadline in disposable Redis. The open page returned to upload with an expiry notice. |
| Regression | 124 Python tests passed. The standalone HTTPS backend exercise passed EPUBCheck 5.4.0 with zero messages. Production build, TypeScript, Prettier and Ruff checks passed. |

Screenshots and report.json are local under out/web-qualification. Browser testing covers synthetic Word input in Chromium. Other browsers, physical mobile devices and complete browser journeys for the other inputs remain unverified. The isolated preview strips active content and original native EPUB CSS. Staging and abuse checks are recorded below. Public deployment remains pending.

## Phase 13 — Security and deployment

On 2026-12-21 the private Windows staging profile passed its local checks. The [exercise](../examples/qualify_staging.py) used Caddy 2.10.2, ephemeral HTTPS, Redis 8.12.2, Python 3.12.10, RQ, Chromium, Java 17 and EPUBCheck 5.4.0. Evidence is in out/staging-qualification/report.json and out/phase13-tests.log.

| Check | Observed result |
|---|---|
| Admission | Invalid fixture rejected before a job was created. Caddy replaced a forged client IP. Session and IP budgets each returned 429. Chromium completed upload, analysis and reset. |
| Converter | An AppContainer read its own synthetic source, could not write it or read the neighboring canary, and could not connect to a reachable loopback listener. The sandboxed DOCX conversion and EPUBCheck completed with zero validator messages. |
| Preview and delivery | SSE replay resumed from the last event. Preview enforced sandbox CSP and rejected a foreign session. The EPUB matched its checked report hash. |
| Retention | Explicit deletion, orphan cleanup after removal of the Redis job record and forced expiry during sandbox execution passed. The final job directory was empty. |
| Regression | 141 Python tests passed. TypeScript, web production build and Ruff passed. |

The gateway and worker ran locally on Windows. Siteverify and the browser challenge used offline fixtures. The staging journey exercised synthetic DOCX. Native EPUB is covered separately by the engine and job tests. See [security limits](SECURITY.md#private-staging-controls) for disk sampling and host assumptions. Public deployment, Linux isolation, live Cloudflare verification and production qualification remain pending.

## Phase 14 private qualification

On 2026-12-21 the [18-job exercise](TESTING.md#phase-14-production-qualification) exited successfully on Windows 11 with one standard worker, four logical processors assigned, queue limit four, 8 GiB disk reserve and offline Turnstile. Local evidence is in `out/production-qualification/20261221T133458Z` under load.json, readers.json, summary.json and per-job QA files and screenshots. The run used Python 3.12.12, Temurin 17.0.21.1, Redis 8.12.2, Caddy 2.10.2, EPUBCheck 5.4.0, EbookLib 0.21, EPUB.js 0.3.93 and Chromium 159.0.8154.112.

| Input | Jobs passed | Median seconds | p95 and p99 seconds | Jobs per active minute in dedicated batches |
|---|---:|---:|---:|---:|
| DOCX | 9/9 | 72.866 | 92.887 | 1.809 |
| EPUB | 9/9 | 42.296 | 65.282 | 3.627 |

The first attempt timed out during sandbox startup and left a locked runtime DLL at teardown. The retry checked access isolation and ran a synthetic conversion with EPUBCheck before starting the client clock. This took 432.935 seconds. The six batches took 406.846 active seconds plus a separate 61-second admission cooldown. The first measured DOCX still took 53.451 seconds in analysis. Each route has only nine samples, so both upper percentiles equal the maximum. Across batches the highest sampled process-tree RSS was 527,265,792 bytes, scratch usage was 1,322,341 bytes and three jobs waited. No sustained capacity threshold was set.

All downloaded EPUBs matched their QA hashes with zero final validator messages. Seven valid EPUBs were unchanged. Repairs corrected an EPUB 2 navigation path and restored the EPUB 3 mimetype entry. Ordered text, emphasis, chapter navigation and layout passed at 390 and 768 pixels. Review of all 12 distinct opening screenshots among 36 captures showed no horizontal clipping. Each batch purged its jobs and the successful stack removed its temporary directory. The proxy log filter and nested process shutdown changes were tested separately after the retry started. All 31 backend job cases passed across the main run and a DOC rerun after installing POI. Nine report and stack tests passed.

Keep public admission closed. The sample covers synthetic prose and short bursts. Hardware checks, sustained testing on the deployment host, live admission controls and provider rates are outstanding. Cost fields remain null.

### Cold startup comparison

The 2026-12-21 rerun in `out/production-qualification/20261221T140033Z` used the same versions, four logical processors, single worker, fixture matrix and queue limit. Compare `comparison.csv` in that directory against `20261221T133458Z`. Both runs passed all 18 jobs, including two repairs, with zero final EPUBCheck messages. The reader reports matched and all 36 PNGs were byte-identical.

| Metric | Original | Rerun |
|---|---:|---:|
| Cold sandbox preflight | 432.935 s | 227.242 s |
| Active batches | 406.846 s | 251.058 s |
| Upload cooldown | 61 s | 61 s |
| DOCX median / p95 | 72.866 / 92.887 s | 41.093 / 66.548 s |
| EPUB median / p95 | 42.296 / 65.282 s | 30.421 / 56.888 s |
| Jobs per active minute | 2.655 | 4.302 |
| Peak sampled batch RSS | 527,265,792 bytes | 634,548,224 bytes |

A separate sequential probe reproduced the delay at 430.141 seconds. Copying the runtime took 2 seconds outside this measurement. Overlapping first imports in five short-lived sandbox children reduced the fresh preflight by 47.5%. The rerun spent 121.053 seconds loading dependencies and testing isolation, 49.434 seconds on remaining imports and book generation, 7.547 seconds validating and 49.208 seconds in other launch and teardown work. A separate previously loaded runtime took 11.64 seconds. No persistent cache, permission changes or timeout increases were needed for the optimization.

All six batches finished faster. Five individual jobs took longer, including the EPUB 3 repair and large EPUB. Scheduling order differed between concurrent submissions. Peak sampled batch memory increased 20.35%. This measurement excludes preflight helpers. Some independent browser tests overlapped startup. One run per configuration cannot isolate the cause of every timing difference or establish sustained capacity.

The web exercise passed at 390 and 1440 pixels with two verified revisions, a simulated capabilities outage, retry, dismissible input errors, keyboard navigation and expiry cleanup. A separate 320-pixel check covered EPUB selection, guidance, overflow and focus on removal. The initial 404 was the automatic favicon request. After the load test, local and staging servers were updated to return 204 for that request. The web rerun and gateway regression passed. The intentional outage and interrupted event stream generated network errors and Windows connection resets. No uncaught page exceptions were reported.

## Phase 17 · Word pagination and structure

Local verification used [synthetic DOCX and binary DOC samples](../tests/test_word_layout.py). Apache POI read the stored DOC fixture with headless Java. Tests read file records directly without invoking an office application or querying a printer.

- Classic produced five spine entries for the title page, copyright page, dedication, opening chapter and epilogue. A break within the chapter kept its prose in that chapter. Both inputs retained Roman and decimal numbering evidence and a restart at one.
- Preserve formatting kept the original single spine entry with five CSS break markers. Both modes passed EPUBCheck on both formats. A separate Modern and Elegant run checked the five navigation labels, spine length, EPUBCheck and unchanged source hashes for each format.
- The static web build and TypeScript check passed. The [Chromium journey](../examples/qualify_web.py) at 390 and 1440 pixels included analysis of an unlabeled DOCX, five regions, the dedication in region three, four manual breaks in the report and an EPUB hash check. The deliberate outage and dropped event stream produced network errors during recovery testing.

These heuristics use saved layout evidence and English text patterns. Automatic page wraps depend on rendering, and missing pagination cannot be recovered exactly. Binary DOC browser upload, physical readers and a representative collection of author manuscripts remain outside this check.

The complete local regression run passed all 146 tests with EPUBCheck, POI, Redis and Caddy available. Ruff and git diff --check passed. Phase 18 remains pending.

## Phase 18 · Word element coverage

The local full suite passed all 151 tests collected at launch. After adding two more cases for typed patterns and ordinary prose and extending rendered checks, the focused engine and Word run passed all 36 tests. These runs overlap. Ruff, git diff --check, the web build and TypeScript passed.

The [synthetic inventory](../tests/test_word_elements.py) exercised all 42 categories in DOCX, counting lists and tables together. Each preset passed EPUBCheck and showed the expected CSS classes. Headless Chromium checked chapter and subtitle sizing, captions, opening and body indents and overflow at 390 pixels. The browser journey passed at 390 and 1440 pixels with opening-paragraph counts. The separate reader exercise verified navigation with EbookLib and Chromium and regenerated the three preset samples. The web and engine preview hashes match their respective samples.

The DOC tests cover binary prose and pagination. DOC notes still require a DOCX export. Typed notes and tab-separated rows receive styling without synthetic links or structural conversion. Saved TOC fields are read from cached text only. Unknown or unfinished fields require review. English inference can misclassify ambiguous lines. No physical reader or representative author corpus was used.

## Phases 19 and 20 · Confidence and Word role corrections

Local verification used the [confidence and correction tests](../tests/test_word_review.py) and the [web journey](../examples/qualify_web.py). The production web build, TypeScript, Ruff and whitespace checks passed. At that time Chromium also exercised a role review panel. That panel has since been removed from the web app, so its result no longer describes the product. Role corrections remain covered through the API tests. The simulated service outage and event interruption produced expected network errors.

A separate export exercise applied a dedication-to-body correction to synthetic DOC and DOCX files with Classic, Modern and Elegant. All six EPUBs passed EPUBCheck. Each retained the original line once, omitted the dedication navigation entry and used the confirmed title and author. The baseline model remained unchanged. Confidence describes the evidence available to the local rules. Accuracy on author manuscripts and physical readers has not been measured.

The full local regression suite passed all 156 tests with EPUBCheck, POI, Redis, Caddy and Chromium enabled.

## Phase 21 · Conversion review fixes

Checked locally on 2026-12-23 with synthetic files. The full suite passed 215 tests with 1 skipped (see [testing](TESTING.md#conversion-review-fixes)). All 33 DOCX feature samples and 6 DOC samples that had failed or lost formatting in the review, plus 7 of 10 PDF samples, built in two designs each. All 92 EPUBs passed EPUBCheck 5.4.0 without errors or warnings. The other 3 PDFs, one with a borderless table and two with text over artwork, are refused for reflow with a plain explanation and offered as fixed layout. A 20-page photo PDF that had exceeded the size limit became a 26 MB fixed-layout EPUB at 144 dpi with compressed pictures.

The [web journey](../examples/qualify_web.py) passed in Chromium at 390 and 1440 pixels, including a locked PDF, the language choice, header removal, a chapter correction and a title-based file name.

Limits:

- DOC footnotes and endnotes are refused with a request for a DOCX copy. No sample was available for DOC text boxes, so that path is untested.
- Borderless tables are not rebuilt. The page is kept as a picture, or the PDF is offered as fixed layout.
- Text recognition was tested in English only. Other languages need their Tesseract data installed.
- No physical reader, author manuscript or non-Chromium browser was used. The two private print books from the [output audit](OUTPUT-AUDIT.md) were not available, so they were not converted again after these changes.

## Paged reader

Checked locally on 2026-12-23 with synthetic books in Chromium, using foliate-js 1.0.1 inside the opaque sandbox. The [web journey](../examples/qualify_web.py) passed at 390 and 1440 pixels, including page turns by button, tap and arrow key, movement between chapters and a check that no text is cut off at a page edge. A separate run with simulated touch input covered sideways swipes, taps, vertical swipes that scroll the web page, keeping the place after a resize, manual Word breaks, a tall picture and fixed PDF pages. The frame stayed unable to read its parent page. The TypeScript check, web build and job tests passed (39 passed, 1 skipped). Other Python suites were not rerun because no backend code changed. Real tablets, Kindle hardware and other browsers were not tested.

## Cleaner generated files

Checked locally on 2026-12-23 with synthetic books, after the file names, IDs, classes, text runs and stylesheet were [cleaned up](FORMATTING-ENGINE.md#generated-files). The full suite passed 243 tests with 1 skipped, and the [web journey](../examples/qualify_web.py) passed in Chromium. Six books in four designs were built with the old and new code. All 24 new EPUBs passed EPUBCheck 5.4.0 without errors or warnings. In Chromium at 390 and 768 pixels every visible character kept its style, and body text kept its position within half a pixel across. The exception is Modern headings that were already bold in Word, which no longer use Arial Black, so one long heading takes a line less. No physical reader was used.

## Restyled EPUB input

Checked locally on 2026-12-23. The full suite passed 263 tests with 1 skipped. Of 144 distinct local EPUBs, mostly BookHiiv output from synthetic and private books, 137 were read, rebuilt in all three templates and read back with identical text. The other 7 hold only pictures and were refused. A synthetic EPUB 2 in the style of other tools passed EPUBCheck 5.4.0 without messages in all three templates. The [web journey](../examples/qualify_web.py) passed in Chromium, including repair, a template change, an edited title and an unticked chapter on a re-uploaded book.

Limits: commercially produced EPUBs and physical readers were not tested. CSS selectors with attributes, siblings or pseudo classes are ignored when looking for emphasis, so such italics can be lost. Replacing the cover is not offered for EPUB input.
