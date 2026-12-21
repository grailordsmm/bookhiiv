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

Word accepts classic, modern, elegant or preserve. Supply --title and --author when missing. Optional --publisher, --isbn and --cover add metadata or a local PNG, JPEG or GIF cover. The recommendation is advisory. Use --no-repair to disable safe fixes. Existing EPUBs keep their version and design. Never overwrite the source.

The command prints a JSON report on standard output. Check inferred headings, substitutions and validation messages. An unresolved validation error returns a nonzero status and no output EPUB. Use only trusted local files until the public worker sandbox is implemented. No office software or printer integration is used.

## PDF to EPUB 3

Choose a layout explicitly. Reflowable output uses a Word design and lets readers resize text. Fixed layout preserves each page as an image, losing text search, selection and interactive links. Both require a language. Supply `--title` and `--author` if the PDF lacks usable metadata.

Install the English OCR data for scanned or mixed reflow. The installer verifies the download and conversion runs locally. These examples use the QA sample generator.

```powershell
python -m pip install -r requirements-qa.txt
python tools/install_ocr.py
python -m examples.pdf_samples
python -m backend out/pdf/novel.pdf out/novel.epub --layout reflowable --language en --design classic --remove-running-matter
python -m backend out/pdf/mixed.pdf out/mixed.epub --layout reflowable --language en --design preserve
python -m backend out/pdf/illustrated.pdf out/illustrated.epub --layout fixed --language en
```

Review the reported reading order and OCR against the original. Repeated headers and footers stay unless you request removal. See [PDF limits and results](specs/QUALIFICATION.md#phase-8--pdf).

## IDML to reflowable EPUB 3

Use a structured IDML archive with single-page spreads, translated rectangular frames and complete stories. Supply title, author, language and design. Run the qualification command after setting up the verification dependencies below to generate the sample.

```powershell
python -m backend out/idml/qualification/coast.idml out/coast.epub --language en --title Coast --author Lee --design preserve
```

Inspect analysis.threads, readingOrder and warnings against the source. The local profile accepts original raster images stored inside the archive with relative Links/ references. Ordinary external InDesign links require review. For native INDD, complex spreads or exact page appearance, export EPUB in InDesign. See [Phase 9 limits](specs/QUALIFICATION.md#phase-9--idml-and-indd).

## Optional local KFX

Install the separate Python worker only for trusted, authorized books. The installer needs Git and downloads pinned open-source tools into .tools. It stops if the upstream KFX Input ZIP changes. Keep a copy of the verified ZIP for repeat installs. The [qualification record](specs/QUALIFICATION.md#phase-10--kfx) lists versions, rights, limits and checks.

```powershell
python tools/install_kfx.py
python -m examples.qualify_kfx
python -m backend out/pdf/qualification/novel.pdf out/novel.epub --layout reflowable --remove-running-matter --language en --design classic --kfx out/novel.kfx
```

The last example uses the PDF fixture from `python -m examples.qualify_pdf`. Choose fresh output names. Omitting --kfx keeps the existing EPUB-only flow. With --kfx, inspect outputs.kfx.status before using a file. A partial result keeps the checked EPUB and gives a reason. The CLI returns success for a usable EPUB even when KFX fails. KFX uses reader styling and only accepts simple English Classic chapters.

## Local web app

Complete the [backend setup](#local-backend), including BOOKHIIV_TEST_REDIS and EPUBCHECK_JAR. From the repository root with the Python environment active and Node 24 installed, run

```powershell
npm.cmd --prefix apps/web ci
npm.cmd --prefix apps/web run build
npm.cmd --prefix apps/web run check
python -m examples.local_web
```

Open [BookHiiv](http://localhost:8012) in Chromium. Use the exact localhost address so the browser accepts the session cookies. The launcher starts its own temporary Redis instance, API, standard and heavy workers and cleanup process. Stop the stack with Ctrl+C or run `New-Item -ItemType File -Force out/stop-local-web` from the repository root. Stopping discards temporary sessions. Rebuild after frontend edits.

Use trusted files only. Keep this development server on loopback. The 50 MB upload limit applies to DOC, DOCX, PDF, IDML and EPUB. Output is EPUB with a separate QA report.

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
python -m examples.qualify_idml
```

Install POI and set EPUBCHECK_JAR before running the full integration suite. The Java tests otherwise skip. Qualification uses out/sample.docx, replaces synthetic samples under out/qualification and can use CHROMIUM_PATH for an existing Chromium executable. Keep QA-only dependencies separate from the application environment.

## Optional Word analysis

AI is off by default. The built-in English classifier works offline and requires no credentials. Generate a synthetic example and check its EPUB with the existing Java setup.

```powershell
python -m examples.ai_proof
python -m backend out/ai-proof/evaluation.docx out/advice.epub --language en --design classic --ai local
python -m backend out/ai-proof/evaluation.docx out/chapters.epub --language en --design classic --ai local --apply-headings
```

The first conversion reports suggestions only. The second allows eligible chapter splits on an unstructured Word source. Check analysis.applied and analysis.review in the JSON report. The original file stays intact. See [AI settings and privacy](specs/AI-ENGINE.md) for external processing and budget requirements.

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
