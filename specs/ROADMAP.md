# Engineering sequence and decision register

## 2026-12-21 · Local engine milestone

Phases 0–6 implemented for the tested local profiles in [qualification](QUALIFICATION.md). The three template samples were approved by the user. Phase 7 passed the [local Word analysis milestone](AI-ENGINE.md). The network adapter has contract tests only. Phase 8 passed [local reflow and fixed-layout qualification](QUALIFICATION.md#phase-8--pdf) on 2026-12-21. Phase 11 passed [local backend qualification](QUALIFICATION.md#phase-11--backend-orchestration) on 2026-12-21. Phase 12 passed [local frontend qualification](QUALIFICATION.md#phase-12--frontend) on 2026-12-21. Phase 13 passed [private Windows staging](QUALIFICATION.md#phase-13--security-and-deployment) on 2026-12-21 with synthetic DOCX and offline Turnstile fixtures. Phase 14 passed the [private 18-job DOCX and EPUB run](QUALIFICATION.md#phase-14-private-qualification) on 2026-12-21. Sustained host capacity, hardware readers and operating costs remain open. Hardware readers, public hosting, additional formats and production testing remain outside this milestone.

| Phase | Work | Evidence required to advance |
|---|---|---|
| 0 | Feasibility and fixture library | Identify permitted tools, benchmark representative files and record unresolved licensing or runtime constraints |
| 1 | Book JSON | Typed schema, reference checks and lossless round trips |
| 2 | DOC and DOCX | Raw and styled fixtures match independently prepared inventories |
| 3 | Template formatting | Classic, Modern and Elegant render distinct approved samples without content drift |
| 4 | Style preservation | Styled Word, poetry and notes retain intended semantics |
| 5 | EPUB generation | Selected builder emits readable EPUB 3 and working TOC |
| 6 | Validation and repair | Native and generated examples pass all applicable gates. Unsafe changes stop for review |
| 7 | Conditional AI | Demonstrate improvement over deterministic baseline on ambiguous cases. Verify opt-out and budget behavior |
| 8 | PDF | Qualify reflow and fixed layout separately, including mixed scans |
| 9 | Deferred | InDesign conversion is outside the current Word and PDF scope. |
| 10 | Retired | EPUB is the only book output. |
| 11 | Backend orchestration | Verify API, queue, cancellation, recovery, SSE and expiry across revisions |
| 12 | Frontend | Complete the six-step anonymous journey and adjustment flow |
| 13 | Security and deployment | Pass abuse, isolation, preview and cleanup tests on staging |
| 14 | Production qualification | Review quality, reader compatibility, load, capacity and operating cost for each enabled route |
| 15 | [Conversion output audit](OUTPUT-AUDIT.md) | Capture baseline failures and compare representative outputs with independent reference material before editing |
| 16 | [Conversion fidelity corrections](OUTPUT-AUDIT.md) | Recheck source inventory, navigation, visual samples and residual differences after fixes |
| 17 | [Word pagination and automatic structure](FORMATTING-ENGINE.md#automatic-word-structure) | Check DOC and DOCX page boundaries, front matter, chapter navigation, direct conversion, preset exports and browser analysis |
| 18 | [Word element detection and styling](FORMATTING-ENGINE.md#fixed-word-presets-version-3) | Verify all 42 categories across three preset exports, contents handling, ambiguous prose and source integrity |
| 19 | Word confidence and evidence | Check explicit, contextual and ambiguous lines on the immutable source |
| 20 | Internal Word role corrections | Validate role changes, navigation, revision isolation and template-only behavior through the API. The earlier review panel was removed from the web app |
| 21 | Conversion review fixes | Convert rich Word and PDF features with warnings, explain refusals, correct chapters, offer header removal and pass the [recorded checks](QUALIFICATION.md#phase-21--conversion-review-fixes) |

## Open decisions

| Decision | Evidence needed | Until resolved |
|---|---|---|
| PDF hosting | Review the [local PDF stack](TECH-STACK.md), bundled notices and corpus fidelity for the deployment target | Keep PDF conversion local |
| External AI | Before public use, verify OpenAI model, terms, token rates, real usage and independent calibration | Local analysis only |
| Public capacity | Benchmark safe archive, runtime, rate and queue limits, OCR quality, visual tolerances and cost | Keep public admission closed until limits are tested |

When resolving a row record the date, decision, tested versions, evidence location, remaining limitations and affected specs. Revisit when tools or hosting conditions change.
