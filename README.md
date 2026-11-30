# SpecMut — Autonomous API Test Generator & Mutation Validator

**SpecMut** is a CLI tool, FastAPI microservice, and real-time Web Console that generates adversarial `pytest` + `httpx` test suites from **OpenAPI 3.x specifications or directly from backend source code**, and **proves test suite quality using AST/CST and HTTP-Proxy mutation testing**.

> **The Problem:** AI coding assistants generate backend endpoints and tests in seconds, yet LLM-written tests overwhelmingly cover only the "happy path" (`HTTP 200/201`). Validation gaps, off-by-one boundaries, and missing authorization guards slip into production with 100% test pass rates.
>
> **The Solution:** SpecMut parses `openapi.json` (with automatic domain chunking) or infers routes directly from source code (`FastAPI`, `Flask`, `Django`, `Express/Node.js`, `C++`), synthesizes adversarial tests, injects systematic faults into Python ASTs, JS/TS/C++ syntax trees, or live HTTP traffic, isolates pre-existing baseline bugs, and autonomously closes coverage gaps via `--auto-refine` loops with SQLite-backed A/B tracking.

---

## Architecture

```mermaid
flowchart LR
    A1[openapi.json<br/>URL or File] --> B[OpenAPI Parser /<br/>Source Route Analyzer]
    A2[Backend Source Code<br/>Flask / FastAPI / Node / C++] --> B
    B --> C[LLM Test Generator<br/>OpenAI-compatible / Ollama / Mock]
    C --> D[AST Sanitizer & Refiner<br/>Syntax, Safety & Deduplication]
    D --> E[Pytest + HTTPX Suite]

    F[Python ASGI / WSGI Service] --> G1[Python AST Engine<br/>7 Fault Operators]
    G1 --> H1[In-Process ASGI /<br/>Isolated Process Runner]

    I[JS / TS / C++ Service] --> G2[Tree-Sitter CST Engine<br/>Polyglot Mutator]
    G2 --> H2[Sandbox Runner<br/>--build-cmd & --run-cmd]

    J[Any REST Service<br/>Go / Rust / Java / C#] --> G3[HTTP-Proxy Fault Mutator<br/>Schema-Aware Contract Faults]
    G3 --> H3[Parallel Reverse Proxy Pool]

    E --> H1
    E --> H2
    E --> H3

    H1 --> K{Score < Threshold<br/>& --auto-refine?}
    H2 --> K
    H3 --> K
    K -- Yes --> D
    K -- No --> L[SQLite History, A/B Comparator & Reports]
```

---

## Key Capabilities

* **OpenAPI-First & Code-First Generation (`--spec` Optional):** Generates tests from `openapi.json` (with tag/prefix chunking for large specs) or directly from raw source files (`--target`) when no OpenAPI schema exists, supporting both JSON REST APIs and HTML form/cookie-session apps.
* **Autonomous Closed-Loop Refinement (`--auto-refine N`):** Automatically feeds `unified_diff` patches of survived mutants back into the LLM, merges deduplicated regression tests via AST, and re-runs the mutation campaign until `--min-score` is reached in a single command.
* **In-Process ASGI Transport & Isolated Process Sandboxes:** Routes `httpx.Client` requests directly into ASGI memory (`httpx.ASGITransport`) via a custom `pytest` plugin without TCP port overhead, or spawns isolated workspace copies (including local SQLite databases) via `--run-cmd` for Flask/WSGI, Node.js, and compiled binaries.
* **White-Box Python AST Mutator (7 Operators):**
  * `status_code` — downgrades `4xx` / `201` responses to `200 OK`
  * `guard_removal` — replaces `if <cond>: raise ...` guards with `pass`
  * `boundary_cmp` — shifts boundaries and inverts comparisons (`>=` ↔ `>`, `<=` ↔ `<`, `==` ↔ `!=`, `is` ↔ `is not`)
  * `bool_logic` — flips `and` ↔ `or`
  * `unary_not` — removes logical negation (`not x` → `x`)
  * `arithmetic` — swaps `+` ↔ `-`
  * `return_value` — flips `return True` ↔ `return False` and empties non-empty returned collections
  * Automatically ignores `logger.*` / `logging.*` calls to prevent equivalent mutants.
* **Polyglot `tree-sitter` CST Mutator (JS / TS / C++):** Parses `.js`, `.jsx`, `.ts`, `.tsx`, `.cpp`, `.cc`, `.cxx`, `.hpp`, and `.h` directly from Python without compiler plugins, filtering out CLI bootstrap lines (`process.argv`, `argv`, `argc`) and supporting pre-start builds via `--build-cmd`.
* **Schema-Aware Black-Box HTTP-Proxy Mutator (`proxy-mutate`):** Runs a parallel reverse proxy pool between tests and any running REST service (Go, Node.js, Java, C#, Rust) to inject live response faults (`4xx -> 200`, `500`, stripping/nullifying `required` OpenAPI response fields, empty `{}` payloads) without source code access.
* **Baseline Bug Triage & Console Diagnostics:** Runs JUnit XML baseline verification before mutating, isolates tests failing on unmodified code into a separate defect table, and prints full server/test failure tracebacks directly in the console on `Baseline: FAILED`.
* **Built-in Web Console:** Dark/Light themes with radial transitions, RU/EN localization, real-time Server-Sent Events (SSE) progress streaming, operator breakdown bars, diff inspector, SQLite run history modal, and one-click refinement + A/B rerun.

---

## Quickstart

### 1. Clone and install dependencies with `uv`
```bash
git clone [https://github.com/slavka133/specmut.git](https://github.com/slavka133/specmut.git)
cd specmut
uv sync
cp .env.example .env
```

### 2. Launch the Web Console
```bash
uv run specmut serve --port 8080
```
Open **`http://127.0.0.1:8080/`** to configure targets (with or without OpenAPI specs), stream mutations live, inspect `unified_diff` patches, refine survived mutants, and compare A/B runs stored in SQLite.

---

## CLI Usage

### 1. Autonomous End-to-End Pipeline (`run`)

**With OpenAPI specification + automatic refinement loop:**
```bash
uv run specmut run \
  --spec tests/fixtures/sample_openapi.json \
  --target demo_app/main.py \
  --target demo_app/service.py \
  --app demo_app.main:app \
  --workers 4 \
  --min-score 85 \
  --auto-refine 2
```

**Code-First mode (no OpenAPI spec, e.g., external Flask / WSGI project):**
Use `{python}` inside `--run-cmd` so SpecMut invokes the interpreter resolved by `uv run --with-requirements`:
```bash
uv run --with-requirements /path/to/flask_app/requirements.txt \
  specmut run \
  --project-root /path/to/flask_app \
  --target /path/to/flask_app/app.py \
  --run-cmd "{python} -m flask --app app run --host 127.0.0.1 --port {port}" \
  --workers 4 \
  --min-score 80 \
  --auto-refine 2
```

### 2. Generate Tests Only (`generate`)
```bash
# From OpenAPI URL or file
uv run specmut generate \
  --spec [http://127.0.0.1:8000/openapi.json](http://127.0.0.1:8000/openapi.json) \
  --out generated_tests/test_api_generated.py

# Directly from source code without OpenAPI
uv run specmut generate \
  --target /path/to/project/app.py \
  --out generated_tests/test_api_generated.py
```

### 3. Validate Existing Tests (`mutate`)
```bash
# Python FastAPI / ASGI (in-process)
uv run specmut mutate \
  --target app/routes.py \
  --target app/services.py \
  --tests generated_tests/test_api_generated.py \
  --app app.main:app \
  --workers 4

# Compiled C++ or TypeScript service with custom build & run commands
uv run specmut mutate \
  --target src/handler.cpp \
  --tests generated_tests/test_api_generated.py \
  --build-cmd "cmake --build build" \
  --run-cmd "./build/api_server --port {port}"
```

### 4. Black-Box HTTP-Proxy Fault Testing (`proxy-mutate`)
```bash
uv run specmut proxy-mutate \
  --spec [http://127.0.0.1:8000/openapi.json](http://127.0.0.1:8000/openapi.json) \
  --tests generated_tests/test_api_generated.py \
  --target-url [http://127.0.0.1:8000](http://127.0.0.1:8000) \
  --workers 4
```

### 5. Manual Refinement Pass (`refine`)
```bash
uv run specmut refine \
  --report reports/report.json \
  --tests generated_tests/test_api_generated.py
```

---

## Reports & Storage Layout (`reports/`)

SpecMut organizes output artifacts into `reports/` depending on how it is invoked:

* **`reports/report.json` & `reports/report.md`:** Written by CLI commands (`run`, `mutate`, `proxy-mutate`) by default (customizable via `--report-dir`). Overwritten on each CLI run so `specmut refine` can immediately consume `reports/report.json`.
* **`reports/job_<id>/report.json` & `report.md`:** Written when jobs are triggered via the Web Console or REST API (`POST /jobs/run`). Each job gets an isolated directory keyed by its 8-character hex `job_id` so concurrent runs never overwrite one another.
* **`reports/specmut_history.db`:** SQLite database storing full job records, generated test suites, reports, and parent-child lineage for A/B comparisons.

---

## HTTP Microservice API

When running `specmut serve`, the following REST & SSE endpoints are exposed alongside Swagger UI (`/docs`):

| Method | Endpoint | Description |
| :--- | :--- | :--- |
| `POST` | `/jobs/run` | Start a generation + mutation job (`spec_source` optional when `target_paths` are given) |
| `GET` | `/jobs/{job_id}/stream` | Stream live mutant evaluation events via Server-Sent Events |
| `POST` | `/jobs/{job_id}/refine` | Generate and append targeted tests for survived mutants |
| `POST` | `/jobs/{job_id}/rerun` | Re-run mutation campaign against the refined test suite |
| `GET` | `/jobs/compare/{base_id}/{target_id}` | Compute A/B `Mutation Score` delta and newly killed mutants |
| `GET` | `/jobs` | List persisted run history from SQLite (`specmut_history.db`) |
| `GET` | `/jobs/{job_id}` | Retrieve full job record, generated code, and Markdown report |

---

## LLM Configuration (`.env`)

SpecMut works with Ollama, vLLM, OpenRouter, or any OpenAI-compatible endpoint:

```env
SPECMUT_LLM_BASE_URL=http://localhost:11434/v1
SPECMUT_LLM_API_KEY=ollama
SPECMUT_LLM_MODEL=qwen2.5-coder:7b
SPECMUT_LLM_TEMPERATURE=0.2
SPECMUT_DEFAULT_WORKERS=4
SPECMUT_HISTORY_DB_PATH=reports/specmut_history.db
```

---

## Docker Compose

```bash
docker compose up --build -d
```
Web Console and OpenAPI docs will be available at **`http://127.0.0.1:8080/`** and **`http://127.0.0.1:8080/docs`**.

---

## Development & Quality Checks

```bash
uv run ruff check src demo_app tests
uv run mypy src
uvx vulture src --min-confidence 80
uv run pytest tests/
```