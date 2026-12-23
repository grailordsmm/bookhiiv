# Job lifecycle

The Python state machine owns the following states. Numbers describe processing stages. Multiple stages may share one state. Persist a revision and monotonic event sequence with each atomic transition.

| Stage | State | Input and successful result | Exception |
|---|---|---|---|
| 1 | uploaded → validating | Quarantined upload passes admission and integrity checks | Reject unsafe input and purge |
| 2 | validating | Identify actual source and eligible adapters | Pass a [reason code](SECURITY.md#retention-and-observability). Explain corrupt, locked or unavailable format |
| 3 | extracting | Source adapter produces inventory and evidence | Use only documented [fallbacks](CONVERSION-PIPELINES.md) |
| 4 | analyzing | Derive structure, design, complexity and uncertainties | Mark uncertain items for review |
| 5 | analyzing | Apply [conditional interpretation](AI-ENGINE.md) or record why skipped | Fall back to rules or review |
| 6 | analyzing | Validate Book JSON, page model or native package graph | Stop on unrepresentable content without a safe alternative |
| 7 | awaiting_configuration | Return compatible choices. Wait for valid settings and decisions | Reject invalid choices without losing work |
| 8 | formatting | Apply configuration to a fresh copy of the selected model | Return to configuration for unresolved choices |
| 9 | generating | Build a candidate EPUB or stage native edits | Fail with the source location and cause |
| 10 | validating_epub → quality_checking | Run EPUBCheck and preservation checks | Use the bounded repair branch below |
| 11 | quality_checking → ready | Prepare an isolated preview and report. Publish checked files | Block unsafe preview or failed EPUB |
| 12 | ready → expired | Serve current artifacts until deletion or deadline | Deny access at deadline even if cleanup lags |

## Alternate transitions

- On supported validation findings, validating_epub → repairing → validating_epub. Recheck the whole candidate. Stop under the [repair policy](VALIDATION-REPAIR.md). Blocking findings never advance to ready.
- A reviewable issue in formatting, validating_epub or quality_checking returns to awaiting_configuration with issue IDs. Keep the baseline. A new configuration starts formatting, or extracting if new evidence is required. Allow ready → awaiting_configuration when adjusting settings.
- Active work may enter failed or cancelled. A user cancellation stops subprocesses, releases reservations and discards incomplete artifacts. A failed conversion with an intact baseline can also start again with new settings. A retryable failure or cancellation can resume from a verified checkpoint while the source exists. Otherwise request a new upload.
- Any live state may expire. Revoke access first, stop workers, delete files and invalidate queued tasks. Expired is terminal. Connection loss alone never cancels a job.
- On timeout terminate the process tree and remove scratch files. After restart reconcile leases and deadlines. Resume only idempotent stages with intact inputs. Mark unrecoverable jobs failed and clean up. Never blindly replay a billed request.
- Compare job ID, revision, expected state and worker lease before committing output. Ignore duplicate deliveries. Keep old results private when a new revision starts. Enforce the original expiry across all revisions.

## Local implementation

The [store](../backend/jobs/store.py) serializes changes per job and commits the queued identifier and snapshot together in a Redis transaction. The [supervisor](../backend/workers/runner.py) checks the revision, delivery ID, attempt lease, state and absolute deadline before publishing. The engine runs in a separate process with a five-minute budget. Standard and PDF queues use JSON serialization and a local cap of 50 waiting jobs each. A new attempt gets a private directory. Analysis and baseline hashes protect reuse. A PDF with repeated headers has a second baseline without them, with its own hash. QA callbacks record repair and revalidation stages.

Run one cleanup process per local store. Every two seconds it checks marked job directories. It reconciles lost queue deliveries after 60 seconds, fences leases without a heartbeat for 20 seconds, and removes orphaned directories after Redis data loss. A lost active lease becomes a retryable failure. Retry creates a new revision. An expired session is unreadable at the deadline regardless of sweep timing. Only a tombstone with hashed ownership and status survives for up to ten additional minutes. There are no external AI calls or billed stages.
