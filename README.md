# BookHiiv

A local eBook converter with a [browser interface](#local-web-app) and CLI for trusted files. [Project guide](AGENTS.md) · [Roadmap](specs/ROADMAP.md) · [Qualification and limits](specs/QUALIFICATION.md)

## Set up on Windows

Use Python 3.12, JDK 17 and an unpacked EPUBCheck 5.4.0 distribution. Adjust the jar path below. The POI installer fetches pinned Java dependencies from Maven Central and checks them against [the lock file](tools/poi.json). It is only needed for binary DOC input.

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python tools/install_poi.py
$env:EPUBCHECK_JAR = 'C:\tools\epubcheck-5.4.0\epubcheck.jar'
```

## Convert and repair

Run the sample generator once. Use a new output filename for each run. The output directory must already exist and support hard links.

```powershell
python examples/manuscript.py
python -m backend out/sample.docx out/book.epub --language en --design classic
python -m backend tests/fixtures/styled.doc out/legacy.epub --language en --design preserve --title Harbour --author Lee
python -m backend out/book.epub out/checked.epub
```

Word accepts classic, modern, elegant or preserve. Supply --title and --author when missing. Optional --publisher, --isbn and --cover add metadata or a local PNG, JPEG or GIF cover. The recommendation is advisory. Use --no-repair to disable safe fixes. Existing EPUBs keep their version and design unless you pass --design classic, modern or elegant, which builds a restyled EPUB 3. Never overwrite the source.

The command prints a JSON report on standard output. Check inferred headings, substitutions and validation messages. An unresolved validation error returns a nonzero status and no output EPUB. Use only trusted local files until the public worker sandbox is implemented. No office software or printer integration is used.

## PDF to EPUB 3

Docling Parse handles text extraction and page rendering. Install the updated requirements before running the CLI or worker. The default route needs no model download. For optional offline column review, run the following once in the active Python environment and set the two environment variables in the worker process. The model is pinned to the tested revision.

```powershell
python -m pip install docling==2.159.1
hf download docling-project/docling-layout-heron config.json preprocessor_config.json model.safetensors --revision 8f39ad3c0b4c58e9c2d2c84a38465abf757272d8 --local-dir .tools/heron/docling-project--docling-layout-heron
$env:BOOKHIIV_DOCLING_ARTIFACTS = (Resolve-Path .tools/heron).Path
$env:HF_HUB_OFFLINE = "1"
```

Inspect `analysis.layoutReview` for column pages. A disagreement can reflect omitted margins or a different reading order. Review warnings against the source. Model output never replaces extracted text.

Choose a layout explicitly. Reflowable output uses a Word design and lets readers resize text. Fixed layout preserves each page as an image, losing text search, selection and interactive links. Pages of a reflowable PDF that cannot be read reliably are kept as pictures with a warning. Both require a language. Supply `--title` and `--author` if the PDF lacks usable metadata.

Install the English OCR data for scanned or mixed reflow. The installer verifies the download and conversion runs locally. These examples use the QA sample generator.

```powershell
python -m pip install -r requirements-qa.txt
python tools/install_ocr.py
python -m examples.pdf_samples
python -m backend out/pdf/novel.pdf out/novel.epub --layout reflowable --language en --design classic --remove-running-matter
python -m backend out/pdf/mixed.pdf out/mixed.epub --layout reflowable --language en --design preserve
python -m backend out/pdf/illustrated.pdf out/illustrated.epub --layout fixed --language en
```

Review the reported reading order and OCR against the original. In the CLI, repeated headers and footers stay unless you request removal. The web app offers to leave them out when they clearly repeat. See [PDF limits and results](specs/QUALIFICATION.md#phase-8--pdf).

## Local web app

Complete the [backend setup](#local-backend), including BOOKHIIV_TEST_REDIS and EPUBCHECK_JAR. From the repository root with the Python environment active and Node 24 installed, run

```powershell
npm.cmd --prefix apps/web ci
npm.cmd --prefix apps/web run build
npm.cmd --prefix apps/web run check
python -m examples.local_web
```

Open [BookHiiv](http://localhost:8012) in Chromium. Use the exact localhost address so the browser accepts the session cookies. The launcher starts its own temporary Redis instance, API, standard and heavy workers and cleanup process. Stop the stack with Ctrl+C or run `New-Item -ItemType File -Force out/stop-local-web` from the repository root. Stopping discards temporary sessions. Rebuild after frontend edits.

Use trusted files only. Keep this development server on loopback. The 50 MB upload limit applies to DOC, DOCX, PDF and EPUB. Each conversion produces a checked EPUB. Its QA report is available through the API.

For [browser qualification](specs/QUALIFICATION.md#phase-12--frontend), install Playwright Chromium or set CHROMIUM_PATH and run `python -m examples.qualify_web` after building. It uses a separate disposable HTTPS service and writes synthetic screenshots and report.json under out/web-qualification.

## Local backend

Run the setup above, install requirements-qa.txt, and configure the POI, OCR and EPUBCheck dependencies. Use a dedicated Redis server executable. On this Windows workstation the [Redis 8.12.2 MSYS2 archive](https://github.com/redis-windows/redis-windows/releases/tag/8.12.2) without the service was unpacked under .tools/redis. The ZIP SHA-256 was `885bbe7c561448d65b7330a74b173a215a9003ef6299eaf765d6e0f9f775c16a`. No Windows service is needed.

```powershell
$env:BOOKHIIV_TEST_REDIS = (Resolve-Path .tools/redis/Redis-8.12.2-Windows-x64-msys2/redis-server.exe).Path
python -m pytest tests/test_jobs.py -q
python -m examples.qualify_jobs
```

Both commands start disposable loopback Redis instances. Qualification starts the API over HTTPS with a temporary certificate, runs the standard worker and cleanup service, and writes out/jobs-qualification/report.json. It exits after verifying deletion. The tests also exercise the heavy queue. See [results and limits](specs/QUALIFICATION.md#phase-11--backend-orchestration).

For a persistent local development session use trusted files only. Set BOOKHIIV_REDIS to a dedicated private Redis URL with persistence disabled and BOOKHIIV_STORAGE to an absolute private directory reserved for these jobs. Use identical values and the same checkout for every process. Set BOOKHIIV_ORIGIN to the exact HTTPS origin, default https://localhost:8000. Set BOOKHIIV_LOCAL_TOKEN to a fresh random secret in the API process and supply it in the development upload form. Keep it out of client bundles. Start the following in separate terminals using your local TLS key and certificate paths.

```powershell
python -m backend.workers.runner standard
python -m backend.workers.runner heavy
python -m backend.workers.runner cleanup
python -m uvicorn backend.api.main:app --host 127.0.0.1 --port 8000 --no-access-log --no-proxy-headers --ssl-keyfile $env:BOOKHIIV_TLS_KEY --ssl-certfile $env:BOOKHIIV_TLS_CERT
```

Follow the [HTTP contract](specs/API-SPEC.md#local-development-profile) for CSRF, session cookies and request examples. This local profile does not implement public Turnstile admission. Keep it off public networks.

## Verify

```powershell
python -m pip install -r requirements-qa.txt
python tools/install_ocr.py
python -m pytest -q
ruff check backend tests examples tools
python -m playwright install chromium
python -m examples.qualify
python -m examples.qualify_pdf
```

Install POI and set EPUBCHECK_JAR before running the full integration suite. The Java tests otherwise skip. Qualification uses out/sample.docx, replaces synthetic samples under out/qualification and can use CHROMIUM_PATH for an existing Chromium executable. Keep QA-only dependencies separate from the application environment.

## Automatic Word structure

Supported DOC files are converted to temporary DOCX files automatically. This runs locally without Word or a printer. Tables, images, lists and links are kept. DOC files with footnotes or endnotes need a DOCX copy saved in your editor.

Analyze shows a short summary and a recommendation. Preserve formatting keeps source styles and explicit page boundaries while letting text flow across screens. Classic, Modern and Elegant apply [42 categories of book elements](specs/FORMATTING-ENGINE.md#fixed-word-presets-version-3). Both paths keep a chapter number and its adjacent heading together with a single contents entry. A standalone empty Contents page can receive linked chapter entries.

Check the suggested title, author and language, and optionally add a cover. BookHiiv handles structure checks and safe repairs automatically. Use Preview to check the reading order before downloading. Printed page numbers may change, and Word headers and footers are excluded.

## Optional Word analysis

AI is off by default. The built-in English classifier works offline and requires no credentials. Generate a synthetic example and check its EPUB with the existing Java setup.

```powershell
python -m examples.ai_proof
python -m backend out/ai-proof/evaluation.docx out/advice.epub --language en --design classic --ai local
python -m backend out/ai-proof/evaluation.docx out/chapters.epub --language en --design classic --ai local --apply-headings
```

The first command reports AI suggestions only. The second permits additional AI-assisted chapter splits. Automatic preset rules run independently of AI. Check analysis.applied and analysis.review in the JSON report. The original file stays intact. See [AI settings and privacy](specs/AI-ENGINE.md) for external processing and budget requirements.

## Private Windows staging

Run the [staging exercise](examples/qualify_staging.py) from the project root with the virtual environment active. Follow the [local backend](#local-backend) instructions for Redis, Java, EPUBCheck and QA dependencies. Install the Windows dependency from requirements.txt, build the web export, and put Caddy 2.10.2 on PATH. The local copy used for qualification is under .tools/caddy. Set CHROMIUM_PATH to an installed Chromium executable if Playwright has no matching browser. Use only the synthetic sample from examples/manuscript.py.

```powershell
python -m pip install -r requirements-qa.txt
$env:PATH = "$PWD\.tools\caddy;$env:PATH"
if (-not (Test-Path out/sample.docx)) { python examples/manuscript.py }
npm.cmd --prefix apps/web run build
python -m examples.qualify_staging
```

The exercise starts a temporary HTTPS gateway and private services on random loopback ports. It does not use the development session on port 8012. It replaces Cloudflare responses with controlled fixtures and removes the stack on exit. Check the command exit status and [local report](out/staging-qualification/report.json) together. See [deployment](specs/DEPLOYMENT.md) for the profile and limits. Never expose the exercise or the local development token to a public listener.

## Phase 14 qualification

Use the private Windows staging environment above, including the built site and browser. The disposable AppContainer needs read and execute access to the JDK. Use a dedicated JDK directory with no private files. From the project root run

```powershell
python -m pytest -q tests/test_production_report.py tests/test_qualification_stack.py
python -m examples.qualify_production
```

The first sandbox startup can take several minutes on a new runtime. The runner checks isolation and validates a synthetic book inside the sandbox before timing 18 jobs. It writes the startup duration separately. Keep the printed directory under `out/production-qualification` private. See [Phase 14 testing](specs/TESTING.md#phase-14-production-qualification) for the evidence checklist and optional cost calculation.

## Phase 15 and 16 output review

Use authorized local files and fresh output names. Keep reference editions separate from conversion inputs. The read-only comparison reports counts and normalized matches by spine position. It checks readable XHTML only and never decrypts resources. Inspect typography, spacing, images and every reported mismatch separately. See [the audit](specs/OUTPUT-AUDIT.md).

```powershell
python -m backend out/input.pdf out/reflow.epub --layout reflowable --design classic --language en --title "Book title" --author "Author" --remove-running-matter
python -m backend out/input.pdf out/pages.epub --layout fixed --fixed-dpi 108 --language en --title "Book title" --author "Author"
python -m examples.audit_outputs out/reference.epub out/reflow.epub
```

Use margin removal only after reviewing recurring print elements. Fixed PDF output defaults to 144 dpi and is compressed automatically only when the EPUB would be too large. Choose a resolution explicitly to turn that off.

### PDF Preserve fonts

Use the reflowable PDF command with `--design preserve` to recover eligible fonts automatically. The JSON report lists `fontFaces` by family, weight and italic style. A resource key means the face was embedded. A reason describes a fallback. Check the source font license before distributing the EPUB. Read the downloaded book with publisher fonts enabled for typography review. Other designs omit PDF fonts.
