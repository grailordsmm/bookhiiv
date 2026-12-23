# Public access and file privacy

Apply these controls before public traffic. The discussion suggested 50 MB per file, one concurrent job per visitor and one hour of retention. Use 50,000,000 bytes and a hard deadline one hour after upload as initial defaults. A ticket expires no later than the job. Make service limits configurable and display actual values. A future batch of up to three files still observes the concurrency limit.

## Admission and isolation

- Verify Turnstile server-side. Rate-limit upload, analysis, retries, expensive processing and downloads by trusted client IP and anonymous session. Cap aggregate queue depth. Reject excess requests before allocating expensive work.
- Issue random session credentials in Secure, HttpOnly, SameSite cookies. Verify origin and CSRF protection on mutations. Authorize every status, stream, preview, cover, report and file request. Job IDs alone grant no access. Scope random tickets to job, revision, artifact and expiry. Revoke on reset.
- Stream uploads into private quarantine under generated names. Enforce size while reading. Match extension, MIME, signature and internal structure. Reject corruption, encryption and unsupported content. Decode and validate covers separately.
- Bound archive entry counts, expansion ratio, nesting and total decompressed bytes. Reject traversal, absolute paths, symlinks and collisions. Disable XML external entities, macros, scripts and remote resource fetching.
- Run converters as non-root with restricted mounts, no host socket, no public network, and enforced CPU, memory, disk, process and time ceilings. Keep provider secrets only in the [AI service](AI-ENGINE.md).
- Sanitize preview XHTML, CSS and resources. Render under a separate restricted origin or opaque sandbox. Block book scripts, forms, external loads, top navigation and access to session credentials. Isolate preview changes from downloadable content.

## Retention and observability

Exclude manuscripts, derived artifacts and transient queues from backups. Log opaque correlation IDs, stage durations, counts and error codes. Never log file contents, original names, raw provider messages, cookies or download tokens. The worker reports a refusal as a code only. The supervisor maps it to a fixed sentence in [reasons.py](../backend/reasons.py) and replaces unknown codes with a general one, so exception text never reaches job state or the page. Show privacy terms before upload and disclose external processing before consent.

On failed attempts remove scratch files immediately. Keep only safe retry inputs and diagnostics until deletion or expiry. Purge rejected unsafe uploads immediately. At deletion or deadline revoke access synchronously and remove source, copies, extracts, covers, previews, AI cache, reports, tickets and queue records. Retry failed deletion and alert on overdue files. A scheduled orphan sweep must work even after Redis loss. Test these controls under [release checks](TESTING.md).

## Private staging controls

The [admission module](../backend/api/admission.py) checks proxy identity and applies one-minute Redis counters before multipart parsing. The upload limit is six attempts per session and twelve per IP. Separate counters cover analysis, conversion, retry, cover, preview, ticket and download operations. An anonymous session lock prevents overlapping uploads even if the job cookie disappears. A shared lock serializes queue capacity checks and enqueue operations.

The [Windows launcher](../backend/workers/windows.py) grants each temporary AppContainer read access to one job and modification rights in its attempt directory. It requests no network capabilities. A Job Object limits the process tree to eight processes, 1536 MiB and 120 seconds of user CPU time. The supervisor enforces a 300-second wall limit. The launcher polls attempt file sizes every 100 ms and stops work above 512 MiB. This allows transient overshoot and does not provide a filesystem quota. The API still handles multipart parsing and cover decoding outside the converter sandbox.

Staging uses the same allowlisted preview and opaque reader as the local app. [Package checks](../backend/packages.py) reject path aliases, links, nested ZIP signatures and excessive expansion before ordinary extraction. Failed cleanup triggers an alert and a retry. The scheduler reconciles marked directories against Redis after state loss. Keep staging private and restricted to synthetic manuscripts until the intended hosting controls are qualified.
