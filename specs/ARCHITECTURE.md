# System boundaries

Cloudflare fronts Caddy on one Linux host. Caddy serves Next.js at / and routes /api to FastAPI. The browser never talks directly to Redis, storage, workers or an AI provider.

| Component | Owns | Boundary |
|---|---|---|
| apps/web | Single-page steps, form state, SSE client and isolated preview | Sends choices and renders server results. Never parses the original as active content. |
| backend/api | Session capability checks, admission, typed requests, status, events and file delivery | Validates options against current server capabilities. Returns quickly for background work. |
| backend/jobs | State machine, revision checks, leases, deadlines and recovery | Sole authority for transitions. Redis holds temporary records and event cursors. RQ transports job identifiers. |
| backend/workers | Standard Word/EPUB work, separate resource-limited PDF/OCR queue and gated output workers | Workers read only assigned files. External conversion processes run isolated from control services. |
| backend/engines | Source adapters, analysis, models, formatting, packaging, QA, repair and reports | Each stage consumes a versioned artifact and emits a new artifact or typed failure. |
| AI service | Budget checks, provider adapter and structured suggestions | Only service permitted to contact an external model. Receives minimal approved samples. |
| Cleanup service | Revoke access, terminate outstanding work, remove artifacts and reconcile orphans | Runs on deletion, failure and a periodic schedule independent of worker success. |

## Data ownership

One anonymous session owns a job. Use an opaque job ID and separate authorization secret. Keep immutable source, extracted baseline, analysis, configuration snapshots, attempt-specific working files, reports and finished artifacts in a private job directory. Store references in Redis. Never put book bytes in queue messages. No permanent database is required.

Record source identity, extractor version, model version and interpretation settings for reuse. A style change creates a new revision from the baseline. A route change may require a different representation. Re-extract only missing information from the original. Publish a revision atomically after QA. Stale workers cannot update a newer revision or recreate deleted data.

The [state machine](ORCHESTRATION.md) controls execution. The [pipeline contract](CONVERSION-PIPELINES.md) controls representation. The [security contract](SECURITY.md) applies at every boundary.
