# Acceptance and regression testing

Build the fixture library before integrating engines. Use synthetic or authorized, de-identified samples. For each fixture record source format, expected route, ordered text and object inventory, allowed changes, expected warnings, review choices and reference renderings. Have a human check the baseline independently of the extractor.

| Fixture | Required observation |
|---|---|
| Raw fiction DOC and DOCX | Matching chapter order, no duplicate chapter labels and a valid result for each template |
| Styled novel | Preserve indents, italics, headings and scene dividers. A template change keeps text intact and reuses extraction |
| Nonfiction | Nested headings, numbered lists and TOC links retain hierarchy |
| Poetry | Stanza gaps, significant spaces and hard line breaks survive |
| Academic book | Tables, citations, superscripts, footnotes and backlinks remain connected |
| Illustrated children's book | Fixed pages match count, aspect ratio and placement without clipping |
| Print novel PDF | Reconstruct paragraphs and retain genuine repeated prose while flagging uncertain running headers |
| Scanned and mixed PDF | OCR runs only where needed. Compare to a human transcript and surface uncertain words |
| Complex InDesign and IDML | Verify threaded order and geometry on enabled workers. Missing resources trigger review. Disabled INDD offers an export alternative. [IDML tests](../tests/test_idml.py) reverse story and frame order, check bounds, marks and original image bytes, and exercise malformed chains, missing fonts and external resources. |
| Optional KFX | Compare decoded metadata, ordered text, whole-block emphasis and every chapter target. [Failure tests](../tests/test_kfx.py) cover altered input, worker absence, timeout, damaged output, inventory mismatch, unsupported profiles and existing destinations. The passing EPUB must stay byte-identical. |
| Damaged and clean EPUB 2 and 3 | Resolve known faults, retain version and source bytes, refuse ambiguous destructive fixes, stop repeated repairs |
| Multilingual book | Preserve Unicode, writing direction and emphasis. Report fallback fonts |
| Large manuscript | Measure time, memory, temporary disk, queue delay and cost. Verify timeout cleanup and admission limits |

## Automated checks

1. Pytest units cover schema round trips, invalid references, routing, template mappings, AI rejection, repair limits and every [state transition](ORCHESTRATION.md). Include duplicate workers, stale results and expiry during generation.
2. Integration tests run actual enabled converters and EPUBCheck. Inject unavailable engines, provider timeout, exhausted budget, invalid AI labels, failed KFX and process restart. Assert predictable fallbacks, no double billing and no stale publications.
3. Playwright covers upload through download, keyboard-only use, narrow and wide layouts, incompatible controls, adjustments, refresh, SSE interruption, polling, cancellation, error recovery, expired access and deletion. Verify downloaded bytes match the checked revision.
4. Use controlled negative fixtures for mismatched formats, archive limits, unsafe paths, active preview content and cross-session access. Verify no external AI calls without consent, no samples in logs and no remaining job data after purge.

## Release evidence

For each enabled route retain fixture IDs, tool versions, gate reports, reference comparisons, manual reader checks, latency percentiles, peak resources and cost per job. Require zero unexplained content differences, zero blocking validation findings and passing privacy tests. Benchmark OCR accuracy, visual fidelity, throughput and spend before setting numeric thresholds. Record accepted thresholds and failures in the [roadmap](ROADMAP.md). An untested route stays disabled.

## Local service checks

[API and queue tests](../tests/test_jobs.py) run against an isolated Redis executable, including duplicate submissions and deliveries, adjustment, stale ticket rejection, review and repair, active cancellation, lease recovery, live SSE and replay, deletion, orphan cleanup and expiry. The [HTTPS exercise](../examples/qualify_jobs.py) uses an actual loopback socket and temporary TLS trust. Follow the [local setup](../README.md#local-backend). These checks cover backend behavior. Public admission tests remain a separate milestone.

## Local browser checks

Run the [web qualification](../examples/qualify_web.py) using the [local instructions](../README.md#local-web-app). Require a real exported build, synthetic DOCX, real workers and EPUBCheck. Check every step for overflow at 390 and 1440 pixels. Test unsupported INDD guidance, disabled layout, keyboard file selection and navigation, drag and drop, Back, reload, preview navigation and comparison, two checked revisions, interruption of the event stream, cancellation, retry, deletion and forced expiry. Verify each downloaded revision against the corresponding QA hash. Report other browsers and source routes separately.

## Phase 13 staging checks

Run the [private staging exercise](../README.md#private-windows-staging) and the complete Python test suite. Require HTTPS proxy admission, IP and session limits, spoofed IP replacement, a Chromium upload and reset, a real sandboxed conversion, SSE reconnect, a restrictive preview policy, foreign-session denial, matching download hash, deletion, expiry during an active attempt and a sweep after job-record loss. The isolation probe must read its own input, fail to modify it, fail to read a different directory and fail to connect to a listening host socket that a control client can reach.

The [job tests](../tests/test_jobs.py) also exercise archive rejection, active preview markup removal, queue saturation, cleanup retry, storage pressure, wrong challenge action or hostname and verifier timeout. Treat live Cloudflare behavior, the eventual host firewall and sustained load as separate checks.

## Phase 14 production qualification

Compare cold launches using newly prepared runtimes. The sandbox probe imports independent module groups concurrently inside the same capability-free AppContainer before generating a synthetic EPUB and validating it. Its five helpers exit before Java launches. Require all imports, file and network canaries and EPUBCheck to pass. The sandbox timer excludes runtime copying and service setup. The breakdown includes imports and canaries, remaining imports and book generation, EPUBCheck and the residual launch and teardown time. Do not compare a repeat launch of a previously loaded runtime to a fresh run.

Use the [private staging setup](../README.md#private-windows-staging) with four logical processors and at least 8 GiB free plus room for scratch files. Run `python -m examples.qualify_production`. Retain the timestamped directory under `out/production-qualification` privately. A failed run can leave partial evidence. Require a successful exit and a fresh summary.

The fixture matrix includes 18 jobs in six batches with one worker. It covers four Word designs including preservation, intact EPUB 3, EPUB 2 and 3 repair and larger synthetic inputs. The runner waits 61 seconds before a batch would exceed the staging IP upload allowance. It records latency through download, including queue time. Batch duration includes deletion. Inspect load.json for individual timings and sampled resource peaks, QA files for validation and readers.json for EbookLib and Chromium EPUB.js checks at 390 and 768 pixels. Review screenshots and actual books independently, including navigation, emphasis, clipping and hardware readers.

[summary.json generation](../examples/production_report.py) verifies the matrix, reader coverage and downloaded hashes against QA. Per-route nearest-rank percentiles include mixed batches. With nine observations per route the p95 and p99 both represent the slowest job. Throughput, resource peaks and cost use only the two single-route batches per route. Sampled process memory can count shared pages more than once. These short bursts cannot establish sustained capacity.

To recheck a run and price it, set the following PowerShell variables to the run directory and actual provider rates, then run

```powershell
python -m examples.production_report $runDirectory --host-usd-hour $hostHourlyRate --epub-usd-gb $egressRate
```

The estimate divides active host time and downloaded EPUB egress in decimal GB by completed jobs. It excludes idle time, cooldowns, retries, other traffic, storage and external services. Missing rates produce null. Run `python -m unittest tests.test_production_report` for synthetic report tests. Before opening admission, repeat under sustained load on the target host, document failures and costs, complete privacy and manual reader checks and record accepted limits in the roadmap.
