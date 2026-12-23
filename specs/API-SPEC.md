# Anonymous HTTP contract

Development baseline derived from the example routes. JSON uses camelCase, timestamps use UTC ISO 8601. All {id} values refer to the same opaque job ID, including session deletion. Bind it to a secure anonymous cookie as specified in [security](SECURITY.md). Require an idempotency key on queued POST requests. Same key and payload replay the existing response within the session. Changed payload with the same key returns 409.

| Method and path | Request | Response |
|---|---|---|
| GET /api/capabilities | None | 200 with enabled inputs, limits, AI availability, target constraints and the session's currentJob snapshot when authorized |
| POST /api/upload | Multipart file, turnstileToken and allowExternalAi boolean | 201 job snapshot in uploaded and session cookie |
| POST /api/analyze | id, revision and optional language | 202 job snapshot. Starts validation and analysis |
| GET /api/analysis/{id} | Session | 200 with source facts, counts, metadata, recommended mode and reason, allowed combinations, warnings, review items and lastConfig for recovery |
| POST /api/cover/{id} | Multipart image and revision | 201 scoped coverId after image validation |
| POST /api/convert | Configuration below | 202 new revision. From ready treat as adjust then submit |
| GET /api/jobs/{id} | Session | 200 latest snapshot including active revision |
| GET /api/jobs/{id}/events | SSE with optional Last-Event-ID | 200 text/event-stream of snapshots |
| POST /api/jobs/{id}/cancel | revision | 202 cancellation requested. Poll until confirmed |
| POST /api/jobs/{id}/retry | revision | 202 new revision from a verified checkpoint |
| GET /api/preview/{id} | Current ready revision | Sanitized HTML. The reader sends revision to reject stale requests. Adding source=true returns extracted text sections when a verified baseline exists. |
| POST /api/jobs/{id}/ticket | revision and kind from epub or report | 200 short-lived scoped download token and expiresAt for an available artifact |
| GET /api/download/{id} | kind query and bearer ticket with session | 200 attachment named after the book title, private and no-store |
| DELETE /api/session/{id} | Session | 204 after access revocation. Repeat safely |

## Conversion request

```json
{
  "id": "job_example", "revision": 0,
  "mode": "apply_template", "template": "classic",
  "metadata": {"title": "Tides", "author": "A. Lee", "language": "en"},
  "coverId": null, "toc": "auto", "autoRepair": true,
  "outputs": ["epub"], "decisions": [],
  "removeRunning": false, "chapters": {}
}
```

Use [mode and template IDs](FORMATTING-ENGINE.md). Require a template only for apply_template, otherwise null. Layout follows the chosen mode and route. Null coverId keeps any existing cover. Metadata may include publisher and ISBN. TOC is auto or preserve when available. The only supported output selection is ["epub"]. Each decision pairs issueId with a server-offered optionId. Reject unknown options, unresolved blocking reviews and stale revisions.

Analysis returns chapters, a map from each reflowable mode to ordered rows of id, label and detected. The chapters object in a conversion maps offered IDs to true (starts a chapter) or false (ordinary text). Send only changes. For a Word template they become role corrections, and an explicit wordOverrides entry for the same block wins. runningMatter is null or holds pages and example. Accept removeRunning only when runningMatter is present and the mode reflows text. The analyze language guides text recognition and hyphen repair. Without it, use the language stored in the file, then English.

## Snapshot and errors

```json
{"id":"job_example","revision":1,"sequence":12,"state":"generating","progress":null,"expiresAt":"2026-12-21T10:00:00Z","artifacts":[],"warnings":[],"error":null,"adjustable":false}
```

Progress is null or measured 0–100. Artifacts list kind, sizeBytes and revision. Warnings contain code, message and optional sourceRef. Error is null or an object with code, message, stage, retryable and optional field. The message explains the cause and the next step in plain language. adjustable is true after a failed conversion that can start again with other settings through POST /api/convert. Return the same error object under error for HTTP failures. Use 404 for unknown or unauthorized jobs, 409 for state conflicts, 410 for known expired sessions, 413 for excessive size, 415 for unsupported type, 422 for invalid choices or locked input, 429 with Retry-After for limits and 503 for unavailable infrastructure.

Send SSE event job with sequence as event ID and snapshot as data. Ignore older sequences. On a gap or reconnect fetch current status, then resume events. Fall back to polling. Close streams at rest and reconnect on resubmission. No stream or ticket may prolong retention.

## Local development profile

The [FastAPI application](../backend/api/main.py) is loopback-only for trusted samples. Configure the [development environment](../README.md#local-backend). Public admission stays closed. See the separate private staging profile below.

1. Fetch capabilities over HTTPS. Keep the Secure, HttpOnly, SameSite Strict cookies and send csrfToken as X-CSRF-Token with the configured Origin on mutations. Provide Content-Length on requests with bodies. Upload one typed multipart file with allowExternalAi=false and the development secret in turnstileToken. There is no external token validation in this profile.
2. Use a fresh Idempotency-Key per analyze, convert or retry operation. Keep the same key when repeating the identical operation. Analysis starts at revision 0. An accepted retry or conversion increments the revision. Follow job events until rest, then fetch the analysis or current status. The latest 64 snapshots are replayable. Refetch status after a gap.
3. The web app omits optional overrides and uses the server default for automatic safe repairs. Inferred source warnings require no acknowledgement. A failed automatic repair blocks delivery. Use the modes, templates, cover flag, toc and reviewItems returned by analysis. Each blocking decision must name its issueId and one of its options. For DOC or DOCX a cover POST takes file and revision. A null cover uses the original baseline. For EPUB input always set toc to preserve. Omit metadata with a preserve mode, which repairs the package. Supply metadata with apply_template, which analysis offers only when the whole book can be read. For generated books provide title, author and language. English is the initial local suggestion. Fixed pages are offered for PDF or existing fixed EPUB only.
4. Request outputs ["epub"]. Use a ticket for epub or report and send Authorization with the Bearer scheme plus the returned token. Tickets expire after at most 60 seconds. The sandboxed preview embeds local raster images, strips active markup and external references and uses generated styles only. Native preview is a reading aid without original CSS.
5. Cancel an active job with its revision. A confirmed cancellation or retryable failure can be retried using its current revision. An adjustable failure accepts a new convert request. Reconfigure a ready job with another convert request. Earlier tickets immediately lose access. DELETE the session when done. A short-lived tombstone lets the owner repeat deletion and receive 410 on later reads.

## Loopback browser profile

The web launcher enables BOOKHIIV_LOCAL_WEB=1 and serves the static export at /. With a configured local secret, loopback peer, loopback origin and matching Host, capabilities also returns a browserToken derived from the CSRF cookie. The UI sends this in the development turnstileToken field. The server secret stays outside the bundle. Other clients receive a null browserToken. The interactive launcher uses Chromium's localhost exception for Secure cookies over HTTP. Automated qualification uses temporary HTTPS. Never expose this development admission mechanism through a proxy or public listener.

## Private staging API

Staging capabilities return admission=turnstile, a public siteKey, a null browserToken and DOCX and EPUB inputs. The web client requests an upload challenge after file selection. The server posts the response to [Cloudflare Siteverify](https://developers.cloudflare.com/turnstile/get-started/server-side-validation/) and checks success, the configured hostname and the upload action. Failure denies admission. The [qualification harness](../examples/qualify_staging.py) supplies deterministic responses in its disposable test process. Normal API startup uses the network adapter.

A 429 indicates a rate, session or queue constraint. Unavailable workers, storage pressure and incomplete readiness block new work with 503. Existing jobs can still be read or deleted when capacity is low. See [deployment](DEPLOYMENT.md#private-windows-staging) for private health probes.

## Word structure analysis

Word analysis returns confidenceCounts, wordRoles and wordReview. Each suggestion has an id, role, confidence, reason, editable flag, optional region and a whitespace-normalized excerpt of up to 120 characters. Treat these excerpts as manuscript data. Conversion accepts an optional wordOverrides object mapping up to 1,000 editable block IDs to offered roles. Reject nonempty changes outside DOC and DOCX template mode. Validate the job, revision, stored analysis, targets and choices. Omitted or empty changes restore automatic classification. lastConfig retains submitted choices. Template QA includes the original confidence counts, substitutions and final element counts without review excerpts.


DOC and DOCX analysis includes wordLayout, regions and typography. A detection can include position with its Word section, source ordinal, region and boundary evidence. The Word QA report also includes wordLayout. Region numbers refer to explicit content boundaries and cannot be used as printed page numbers.

Word analysis and template QA return elementCounts keyed by presentation role. Include opening and body paragraphs in counts only to limit response size. Word analysis returns presetSections and detectedElements alongside original counts. Each detection contains id, sourceRef and role. The template QA report includes detectedElements when populated. Metadata suggestions remain editable. Detection runs locally without an external provider.
