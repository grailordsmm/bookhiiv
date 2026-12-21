# BookHiiv development guide

BookHiiv is a public, anonymous, single-page eBook formatter and converter. This file indexes the development source of truth. These are design contracts, not evidence of working software.

## Reading order

Start with [product scope](specs/PRODUCT-SPEC.md) and [milestones](specs/ROADMAP.md). Follow the relevant contract before editing.

| Question | Owner |
|---|---|
| What does the visitor see? | [UI and UX](specs/UI-UX-SPEC.md) |
| Where does code run and which tools belong there? | [Architecture](specs/ARCHITECTURE.md) and [stack](specs/TECH-STACK.md) |
| Which stage runs next and what crosses the network? | [Orchestration](specs/ORCHESTRATION.md) and [API](specs/API-SPEC.md) |
| How is each source represented? | [Pipelines](specs/CONVERSION-PIPELINES.md) and [Book JSON](specs/BOOK-SCHEMA.md) |
| What may change in the book? | [Formatting](specs/FORMATTING-ENGINE.md), [AI](specs/AI-ENGINE.md) and [validation](specs/VALIDATION-REPAIR.md) |
| How do we protect files and release changes? | [Security](specs/SECURITY.md), [testing](specs/TESTING.md) and [deployment](specs/DEPLOYMENT.md) |

## Working rules

- Use the [planning discussion](https://chatgpt.com/share/6b287d00-7b0c-83ec-a04e-a1bf3546a193) for context. The final architecture review supersedes conflicting earlier suggestions. The preceding three answers supply design, AI and stack details. Earlier explicit web and no-login requirements still apply.
- Follow later user decisions. Update the owning spec, affected examples and acceptance tests together. Resolve conflicts at the owner. Keep provisional choices distinguishable from verified capabilities.
- Start with conversion fixtures and the engine. Keep parsers, formatting, packaging and validation independently testable. Never replace source files, silently drop content or expose unfinished routes.
- Keep real manuscripts, temporary output, credentials and provider payloads outside version control. Use synthetic or authorized fixtures.
- Run affected tests and document what actually passed, what was skipped and why. Do not claim release readiness from a prototype or a valid EPUB alone. See the [local development instructions](README.md) for commands.
