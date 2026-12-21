# Technology decisions

Core means the development baseline. Conditional tools run only for the indicated work. Selection does not establish version compatibility or distribution rights.

| Responsibility | Baseline |
|---|---|
| Web | Next.js with TypeScript, shadcn/ui, Tailwind CSS and Lucide icons |
| API and contracts | Python, FastAPI and Pydantic. Derive frontend types from the API schema. |
| Job execution | Redis, RQ, custom Python transition logic and Server-Sent Events |
| Word | Apache POI HWPF in headless Java for DOC normalization, python-docx and lxml for DOCX and underlying XML |
| Formatting | Python rules, escaped lxml XHTML elements and versioned CSS templates |
| Verification | EPUBCheck on Java, Python and lxml for deterministic repairs, isolated epub.js for preview |
| Hosting | Private filesystem, Docker Compose, Caddy, Cloudflare and Turnstile |
| Testing | Pytest for engines and API, Playwright for user journeys |

## Conditional and pending choices

- Local PDF conversion uses [pdfplumber](https://github.com/jsvine/pdfplumber) 0.11.11 with pdfminer.six 20260107 for positioned text (MIT) and [pypdfium2](https://github.com/pypdfium2-team/pypdfium2) 5.15.2 for page rendering (Apache-2.0 or BSD-3-Clause wrapper, separate PDFium and third-party notices). This separates extraction and rendering without requiring PyMuPDF.
- Selected scan regions use [tesserocr](https://github.com/sirfz/tesserocr) 2.13.0 (MIT), Tesseract 5.5.4 and [English fast data](https://github.com/tesseract-ocr/tessdata_fast) 4.1.0 (Apache-2.0). Use the [checksum installer](../tools/install_ocr.py). Review notices for the exact binary distribution before hosting. Docling remains a candidate for difficult reading order. See [local results](QUALIFICATION.md#phase-8--pdf).
- Use the lxml and zipfile builder. Restrict EbookLib to optional development QA. See [qualification](QUALIFICATION.md).
- Use Pandoc only as a tested fallback for specific extraction gaps. Reserve Calibre for additional outputs. Neither belongs in every conversion.
- Use the built-in English Word classifier offline. The optional OpenAI adapter is advisory and requires explicit consent, a configured model and operator-set limits. See [AI policy](AI-ENGINE.md).
- Local IDML reflow reuses zipfile, lxml and Pillow. See the [native INDD worker assessment](QUALIFICATION.md#native-indd-worker-assessment).
- The optional local [KFX worker](../tools/kfx_worker.py) uses kfxgen 5.25.0 and a separate KFX Input 2.36.0 decoding process in a dedicated Python environment. See [qualification and rights](QUALIFICATION.md#phase-10--kfx). Calibre KFX Output and Kindle Previewer were unavailable and remain unqualified.

Before enabling a dependency record its pinned version, source, runtime requirements, licensing review for intended hosting, fixture results and fallback in the [roadmap](ROADMAP.md).

## Local backend versions

Phase 11 exercised Python 3.12, FastAPI 0.168.3, Uvicorn 0.58.0, redis-py 8.2.1, RQ 3.1.0 and psutil 7.2.2 with Redis 8.12.2 on Windows. See [runtime dependencies](../requirements.txt), [QA dependencies](../requirements-qa.txt), [local setup](../README.md#local-backend) and [qualification](QUALIFICATION.md#phase-11--backend-orchestration). The local preview is an allowlisted HTML rendition with a sandbox response policy. Linux deployment qualification remains pending.

## Local frontend versions

The [static export](../apps/web/package.json) uses Node 24.18.0, Next.js 16.5.3, React 19.3.1 and TypeScript 7.1.2. The local implementation uses scoped class names in plain CSS, a Radix Slot button with class-variance-authority, Lucide and locally served Graphik in regular, medium, semibold and bold weights. The typed client describes the response fields used by the UI manually. Generated schema bindings and Tailwind remain outside this implementation. The sandboxed reader packages filtered sections in memory with JSZip for epub.js 0.3.93. It receives no original archive or session token.
