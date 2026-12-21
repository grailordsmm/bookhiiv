# Conditional interpretation

Rules and local recognition run first. The conversion service must work with external AI disabled. Only the separate AI service may contact one configured provider through a typed adapter.

| Evidence | Next action |
|---|---|
| Consistent Word styles, deterministic navigation or known EPUB errors | Use rules. Skip model calls. |
| Unclear headings, mixed paragraph roles or inconsistent typography | Group similar structures. Ask for text classification or style mapping on unresolved examples. |
| Complex PDF columns or uncertain reading order | Run local layout analysis first. Escalate only unresolved visual regions to a multimodal model. |
| Image-based fixed layout | Preserve pages. Skip semantic inference unless a specific unresolved task requires it. |
| Conflict, low confidence, exhausted budget or provider failure | Preserve known structure, flag uncertainty and request review if it affects fidelity. |

## Adapter contract

Input contains task, candidate IDs, allowed labels, source style and geometry evidence, and the minimum approved sample. Treat document instructions as untrusted text. Do not send entire books. Disclose provider and data use before transfer. Development default is external processing off until the visitor opts in and a server budget is configured.

Example response for a classification request

```json
{"task":"classify","decisions":[{"target":"b1","label":"chapter_heading","confidence":0.98,"evidence":["s1"]}]}
```

Validate with strict Pydantic types. Require exactly task and decisions. Each decision needs a unique in-scope target, an allowed label for that task, finite confidence from 0 to 1 and known evidence IDs. For classify allow chapter_heading, heading, body, quote, verse, caption, note, scene_break, running_header and footer. For map_style restrict labels to supplied style IDs. For recommend_template use the three template IDs. For reading_order use the ordered decisions as a full permutation of candidate IDs with label position. Reject additional fields, unknown IDs, duplicate assignments, code or replacement text.

Only accept suggestions corroborated by source evidence and meeting a task-specific threshold calibrated on [fixtures](TESTING.md). Without calibration, show as advice only. Reading-order changes and possible omissions require review. Never authorize rewriting, deletion, HTML, CSS, packaging, validation overrides or tool execution through model output.

Reserve estimated usage against per-job call, token, image and cost caps before dispatch. Track actual usage across retries and revisions. Cache decisions within that session by sample, task and model version. On timeout, invalid output or depleted allowance, stop escalation, report unresolved issues and continue only where deterministic processing is safe. Log counts and costs without samples.

## Phase 7 local implementation

[Word analysis](../backend/ai/engine.py) runs between extraction and formatting. Default off. Each CLI invocation is a new job. Reuse the same [Session](../backend/ai/session.py) across calls within a job. Its in-memory cache and counters are discarded when the job ends. The later backend must persist that boundary across worker restarts before enabling public use.

- Word evidence includes existing headings, explicit emphasis, font size, alignment, preceding space, image adjacency and line breaks. Only ambiguous short paragraphs are candidates. Skip recognized structures and linked runs. Group identical excerpts and layout evidence. The report lists IDs, scores, review items, existing style suggestions and the recommended template. User-selected design remains authoritative.
- The [local classifier](../backend/ai/local.py) uses Bernoulli naive Bayes trained on synthetic English examples. Local limits are 12 batches, 4,096 whitespace-delimited words, zero images and zero external spend. Each batch has at most six candidates. Non-English local requests return review items without inference.
- Only explicit --apply-headings with --ai local may promote a candidate. Require a score of at least 0.94, a unique chapter-like marker, spacing or isolation, a supporting layout cue, and one unstructured source section. An existing heading, repeated marker, nearby preceding image or failed batch blocks the corresponding change. Rebuild chapter navigation on a copy and compare ordered block IDs and runs with the baseline. All other labels are advisory. Scores are model outputs, not measured probabilities of correctness.
- Suggestions are limited to roles, existing styles and templates. Only classification uses inference in the Word path. The other response contracts are validated separately. There is no PDF or image inference in this milestone.

### Optional external adapter

OpenAI is disabled by default. The explicit pair --ai openai --allow-external-ai permits transmission to OpenAI of ambiguous text snippets, IDs and layout flags. Each snippet is at most 96 characters. Unique samples are limited to one quarter of manuscript character count per analysis. Do not enable for manuscripts without suitable consent. The [service process](../backend/ai/service.py) requests strict [Structured Outputs](https://developers.openai.com/api/docs/guides/structured-outputs) using the Responses API, disables response storage and supplies no tools. This setting does not establish zero provider retention. Review provider terms before production.

| Environment variable | Required meaning |
|---|---|
| OPENAI_API_KEY | Provider secret, never placed in command arguments or reports |
| BOOKHIIV_MODEL | Operator-selected structured-output model ID, preferably a pinned snapshot |
| BOOKHIIV_MAX_CALLS | Maximum external batches per job |
| BOOKHIIV_MAX_TOKENS | Total token allowance across requests and responses |
| BOOKHIIV_MAX_MICRO_USD | Job spending ceiling in millionths of a US dollar |
| BOOKHIIV_MAX_MICRO_USD_PER_TOKEN | Positive integer upper bound for the most expensive applicable token rate, rounded up |

The adapter estimates a conservative token reservation using serialized request bytes plus framing and a 1,024-token output limit. Charge reported token counts at the configured ceiling. This is a local estimate, not an invoice or provider billing guarantee. Missing limits block opt-in. Unknown usage retains the reservation. Timeout, invalid output, budget exhaustion or overrun stops further dispatch. No automatic retries. The OpenAI path has offline contract tests only and cannot apply structural changes.
