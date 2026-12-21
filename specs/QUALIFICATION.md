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

- DOC supports binary Word 97–2003 prose. Request DOCX for embedded objects, notes, lists, tables, complex fields or protected files. The two synthetic DOC fixtures were generated before switching adapters. Tests only read them.
- DOCX supports ordinary text, simple lists and tables, standalone inline images and common note and link structures. Review floating or mixed drawings, explicit page layouts, merged vertical cells, nested numbering, tracked revisions and non-body material separately. Long or ambiguous chapter titles can require correction. Font requests use reader fallbacks. No font embedding or guarantee of print fidelity.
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

On 2026-12-21 the [qualification runner](../examples/qualify_pdf.py) generated five synthetic books. All passed EPUBCheck 5.4.0 with zero messages. Chromium followed all eight navigation links. Timings include validation and represent one local run per file.

| Input | Output | Seconds | Checked |
|---|---|---:|---|
| Novel | Reflow | 4.87 | Three chapter destinations, recurring margins and inline emphasis |
| Scan | Reflow | 5.43 | English text recognized from a page image |
| Mixed | Reflow | 5.16 | Native text, a scanned page and a scanned region beside native content. Twelve OCR words recovered on pages 2 and 3 |
| Columns | Reflow | 4.56 | Left column followed by right column |
| Illustrated | Fixed | 4.88 | Portrait 840 × 1120 and landscape 1120 × 840 CSS pixels |

Reflow stayed within 390 and 768 px viewports. Fixed pages filled their declared viewports. [PDF tests](../tests/test_pdf.py) also compare decoded images against PDFium renders for illustrated and mixed PDFs, verify that fixed layout skips OCR, and check complete and partial scan text layers for duplication. See the [setup and commands](../README.md#pdf-to-epub-3). Regeneration writes PDFs, EPUBs, screenshots and reports.json under out/pdf/qualification.

### Limits

- Only trusted, unlocked PDFs up to 50 MB and 1,000 pages are accepted. Rendering has additional size limits. The tested profile is English, left to right, with simple prose or clearly separated columns. These examples cannot establish accuracy for arbitrary scans or reading orders.
- [Reflow](../backend/pdf/reflow.py) keeps suspected running matter by default. Removal considers the outer 9% at each end of a page and requires repetition on at least two pages and 60% of pages. Review all inferred structure. Complex graphics, links and ambiguous layouts can require manual work or fixed output.
- Pages without native words and image regions covering at least 12% of a page are OCR candidates. Existing words are masked on overlapping full-page scans. Small scans amid text can remain images, and OCR can omit artwork or misread words. Check every OCR region against the source, especially reported locations scoring below 80. Supply alternate local language data through BOOKHIIV_TESSDATA. Only English data was tested.
- [Fixed layout](../backend/pdf/fixed.py) embeds one PNG per page at two pixels per PDF point. It preserves appearance at that resolution and loses searchable text, links and semantic reading order. Verify accessibility and reader compatibility before distribution.

## Phase 9 — IDML and INDD

On 2026-12-21 the [local adapter](../backend/idml.py) qualified for structured IDML reflow. The [synthetic archive](../examples/idml_sample.py) lists story B before A and a continuation before its head. The independent [test inventory](../tests/test_idml.py) expects two pages, three text frames in two threads, two headings, two paragraphs, two italic spans and one original 600 × 240 PNG. The continuation starts at (210, 30) pt and measures 160 × 200 pt. A second test moves it above the head without changing thread order. The text includes an ampersand and accented characters.

| Design | EPUBCheck 5.4.0 | Chromium TOC targets | Original PNG |
|---|---|---|---|
| Preserve | Pass, zero messages | 2/2 | Byte identical |
| Classic | Pass, zero messages | 2/2 | Byte identical |

Run `python -m examples.qualify_idml` with the [QA setup](../README.md#verify). The runner checks rendered text, emphasis, image decoding and horizontal fit at 390 and 768 px. It regenerates the synthetic input, both EPUBs, first-chapter screenshots and reports.json under out/idml/qualification. The sample declares Harbour Serif to exercise a font fallback warning. Missing font status and inherited marks have separate tests.

### Supported profile and limits

- Trusted local archives up to 50 MB. Restrict XML parsing, archive expansion and paths. Validate story ownership, previous and next references, single-page spread dimensions and nonoverlapping rectangular frame bounds. Report the chain and geometry separately because story XML does not provide a verified division into lines per frame.
- Whole stories and independent images are ordered by page and then top to bottom, left to right. Review reading order, overset text and image position against the original. Heading 1 starts a section. Named Heading 1 through 6 styles, basic emphasis, size, alignment and family hints are supported. Fonts are never embedded.
- Only relative Links/ references to in-archive static PNG, JPEG or GIF originals are supported. Preserve original bytes without crops or effects. Missing or external links stop conversion. Missing alternative text and unavailable fonts produce review warnings.
- Multi-page spreads, overlapping frames, rotation, populated master frames, tables, anchored artwork and other complex content require review or an InDesign export. Fixed IDML output stays disabled. This evidence covers a hand-built package only. It does not establish round-trip compatibility with Adobe exports, visual parity, hardware reader support or production readiness.

### Native INDD worker assessment

The local Windows host has InDesign desktop 21.4.1 and a registered InDesign.Application.2026 COM class. No dedicated InDesign Server worker was identified in the checked Adobe installation or on PATH. Desktop presence does not establish unattended automation rights, isolation or reliability. No Adobe application was launched and no native export was tested. Keep INDD disabled until a separately approved environment demonstrates licensed operation, representative reflow and fixed exports, validation, timeout recovery and cleanup. The CLI rejects INDD before ZIP parsing and directs users to export IDML or EPUB.

## Phase 10 — KFX

On 2026-12-21 the [local runner](../examples/qualify_kfx.py) generated the following synthetic examples on Windows with Python 3.12. EPUBCheck 5.4.0 passed all three primary EPUBs with zero messages. All three retained their checked SHA-256 after the optional step.

| Input | Secondary output | Independent decode |
|---|---|---|
| The Lantern, DOCX to Classic EPUB 3 | lantern.kfx, 3,648 bytes | 2 chapter targets, 6 blocks, italics and supplied publisher matched |
| The Sounding Line, PDF reflow to Classic EPUB 3 | novel.kfx, 4,707 bytes | 3 chapter targets, 12 blocks, bold and italics matched. Publisher remained absent |
| Illustrated PDF, fixed EPUB 3 | No KFX, partial result | Unsupported layout rejected before generation. EPUB retained |

[Setup and command](../README.md#optional-local-kfx) regenerate the EPUBs, KFX files and reports.json in out/kfx/qualification. The reports include per-output outcomes, counts and hashes. The [tests](../tests/test_kfx.py) also inject unavailable and failing workers, timeout, bad container, unreadable decode, changed text, marks or navigation and destination conflicts.

### Compatibility and validation

- The opt-in english-prose-v1 profile accepts BookHiiv-generated, checked Classic reflowable EPUB 3 with language en, a single title and creator, optional publisher, 1–100 flat chapters, each with a matching first heading and at least one paragraph. Restrict inline semantics to whole-block bold and italic. Use only authorized, unencrypted material.
- Native packages, fixed pages, other designs, ISBN metadata, illustrations, covers, fonts, tables, lists, notes, links, mixed inline emphasis and nested navigation fall outside this profile. Failure affects only KFX. The primary EPUB remains the authoritative edition.
- [Verification](../backend/kfx.py) compares the reader's reconstructed spine with the checked source, including ordered text per block, supported emphasis, navigation labels and targets, title, creator, language and publisher. Each subprocess has a 60-second timeout. KFX uses its own identifiers and typography. Source CSS, exact page numbers and semantic heading markup are outside the comparison.
- This is a software round trip. The reader and generator share some code ancestry. No Kindle hardware, Amazon upload, bookstore acceptance, visual parity or public worker deployment was tested. The standalone generator uses the pinned project's OEB adapter. Requalify before changing tools or broadening the profile.

### Tools and rights

[Installer](../tools/install_kfx.py) uses [kfxgen 5.25.0](https://github.com/jloutsch/kfxgen/tree/840c5901fd96a7e83e53864caee8fea4df827e91) and [KFX Input 2.36.0](https://www.mobileread.com/forums/showthread.php?t=291290) from the [calibre index](https://plugins.calibre-ebook.com/). The reader ZIP is pinned by SHA-256 in the installer. Both declare GPLv3. The generator's [NOTICE](https://github.com/jloutsch/kfxgen/blob/840c5901fd96a7e83e53864caee8fea4df827e91/NOTICE) identifies the subset of John Howell's library it uses. Standalone dependencies are [pinned separately](../tools/requirements-kfx.txt). The run used neither Kindle Previewer nor Calibre KFX Output.

The [GPLv3 terms](https://choosealicense.com/licenses/gpl-v3/) permit local execution. The test used synthetic manuscripts and kept tool copies local. This review covers that use only. Before distributing a worker or enabling public service, review integration and distribution obligations, corresponding source, notices, bundled dependencies and rights to the supplied content. No Amazon software redistribution or provider authorization is assumed. Keep the public route disabled.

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

The local profile accepts trusted samples with explicit development admission. It does not provide a public Turnstile gate, OS-level isolation, a production reverse proxy or deployment approval. External AI, INDD and KFX are disabled in the service. KFX remains a separate local CLI option. Native preview omits source CSS and active content. The tests exercised forced deadline and lease expiry without waiting an hour. They do not establish load capacity, hardware reader compatibility or the browser journey.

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
