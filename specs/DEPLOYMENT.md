# Deployment plan

Initial sizing hypothesis from the planning discussion is one Ubuntu LTS VPS with 4 vCPU, 8 GB RAM and 80–100 GB SSD. Validate against the large-book and concurrent-load fixtures. Hosting cost and capacity are unverified.

## Compose topology

Expose only Caddy through Cloudflare over HTTPS. Route /api to FastAPI with streaming responses and appropriate idle timeouts for SSE. Route the rest to Next.js. Keep Redis, RQ workers, optional AI service and cleanup scheduler private. Separate standard and heavy queues. Provision Adobe and Kindle workers independently only after qualification. Keep disabled services out of the default deployment.

Configure public origin, trusted proxy settings, private Redis address, scratch volume, session and ticket secrets, Turnstile keys, retention, upload and expansion bounds, queue capacity, process budgets, repair cap and feature flags. Configure provider credentials and usage caps only in the AI service. Keep secrets outside source and client bundles. Align ingress limits with [admission rules](SECURITY.md), allowing multipart overhead.

## Rollout and recovery

1. Pin images and tool versions. Validate configuration and required limits. Start private storage, Redis, workers and cleanup before enabling admission.
2. Check API liveness separately from readiness. Readiness requires writable storage with headroom, Redis, active workers, Java and a successful EPUBCheck smoke test. Probe optional workers separately and hide unavailable routes.
3. In staging, run [acceptance tests](TESTING.md) through the proxy, including real downloads, reconnect, deletion and cleanup after interruption. Confirm limits under load before public rollout.
4. Track queue age, active leases, stage failures, validation failures, worker memory, remaining disk, AI spend and overdue deletions. Stop admission when safe capacity is exhausted. Alert on cleanup failure.
5. For upgrades drain active work or maintain compatible readers for existing job revisions. Roll back to the last tested image set on regression. Disable a failing optional route independently. Reconcile outstanding jobs and sweep orphan directories before resuming traffic.

This is a target topology. No server, production credentials or deployed services are assumed.

## Private Windows staging

The [Windows exercise](../examples/qualify_staging.py) runs the exported Next.js site behind [Caddy](../deploy/Caddyfile), FastAPI without forwarded-header trust, isolated Redis without persistence, a standard RQ worker and scheduled cleanup. Only loopback is used. The exercise issues an ephemeral certificate and trusts it in the test client. It copies a disposable Python and EPUBCheck runtime and starts each conversion in a separate Windows AppContainer. Follow the [setup](../README.md#private-windows-staging). Docker is unnecessary for this profile.

The staging API requires BOOKHIIV_PROFILE=staging, an exact HTTPS BOOKHIIV_ORIGIN, the private proxy peer in BOOKHIIV_PROXY and both TURNSTILE_SITE_KEY and TURNSTILE_SECRET. Leave BOOKHIIV_LOCAL_TOKEN unset and local web admission off. Pass the secret to the API alone. Caddy overwrites X-BookHiiv-IP from the peer address. The service assumes a trusted host with no untrusted processes able to reach the upstream directly. Never use this loopback trust model behind a public CDN.

Set BOOKHIIV_REDIS and BOOKHIIV_STORAGE consistently across processes. The Windows worker requires BOOKHIIV_RUNTIME prepared by tools/staging_runtime.py. The service supports BOOKHIIV_MAX_BYTES up to 50000000, BOOKHIIV_TTL up to 3600 seconds, BOOKHIIV_QUEUE_LIMIT default 50 across queues and BOOKHIIV_MIN_FREE default 536870912 bytes. The gateway allows 65536 additional bytes for multipart framing at the maximum file limit. Keep the private scratch directory outside backups.

The private /health/live endpoint checks the API process. /health/ready requires the profile settings, a storage write and free space, Redis, queue headroom, a cleanup heartbeat, no overdue deletion alert and a standard worker heartbeat after a Java EPUBCheck smoke test. Neither endpoint is exposed by Caddy. Stop admission and investigate cleanup_overdue before increasing capacity. A stale heartbeat expires after 12 seconds. The production Linux and Cloudflare topology above remains unqualified.
