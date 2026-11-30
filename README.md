# SpecMut — OpenAPI Test Generator & Mutation Validator

**SpecMut** is a CLI tool, FastAPI microservice, and real-time Web Console that generates negative and boundary API tests (`pytest` + `httpx`) from any OpenAPI 3.x specification and **proves test suite quality using AST/CST and HTTP-Proxy mutation testing**.

> **The Problem:** AI coding assistants generate backend endpoints and tests in seconds, yet LLM-written tests overwhelmingly cover only the "happy path" (`HTTP 200/201`). Validation gaps, off-by-one boundaries, and missing authorization guards slip into production with 100% test pass rates.
>
> **The Solution:** SpecMut parses `openapi.json` (with automatic domain chunking for large specs), synthesizes adversarial test suites, injects systematic faults into Python ASTs, JavaScript/TypeScript/C++ syntax trees, or live HTTP traffic, isolates pre-existing baseline bugs, and closes coverage gaps via mutation-guided refinement with SQLite-backed A/B tracking.

---

## Architecture

```mermaid
flowchart LR
    A[openapi.json<br/>URL or File] --> B[OpenAPI 3.x Parser<br/>$ref Resolver & Domain Chunker]
    B --> C[LLM Test Generator<br/>OpenAI-compatible / Ollama / Mock]
    C --> D[AST Sanitizer & Refiner<br/>Syntax, Safety & Deduplication]
    D --> E[Pytest + HTTPX Suite]

    F[Python Service] --> G1[Python AST Engine<br/>7 Fault Operators]
    G1 --> H1[In-Process ASGI Runner<br/>Baseline Triage + Workers]

    I[JS / TS / C++ Service] --> G2[Tree-Sitter CST Engine<br/>Polyglot Mutator]
    G2 --> H2[Sandbox Runner<br/>--build-cmd & --run-cmd]

    J[Any REST Service<br/>Go / Rust / Java / C#] --> G3[HTTP-Proxy Fault Mutator<br/>Live Traffic & Contract Faults]
    G3 --> H3[Reverse Proxy Runner]

    E --> H1
    E --> H2
    E --> H3

    H1 --> K[SQLite History & A/B Comparator]
    H2 --> K
    H3 --> K
    K --> L[Web Console SSE / CLI / JSON & MD Reports]
```

---

## Key Capabilities

* **In-Process ASGI Transport (10x Faster Python Runs):** Automatically routes `httpx.Client` requests directly into ASGI memory (`httpx.ASGITransport`) via a custom `pytest` plugin without TCP port binding overhead, falling back seamlessly to `--run-cmd` for WSGI or external servers.
* **White-Box Python AST Mutator (7 Operators):**
  * `status_code` — downgrades `4xx` / `201` responses to `200 OK`
  * `guard_removal` — replaces `if <cond>: raise ...` guards with `pass`
  * `boundary_cmp` — shifts boundaries and inverts comparisons (`>=` ↔ `>`, `<=` ↔ `<`, `==` ↔ `!=`, `is` ↔ `is not`)
  * `bool_logic` — flips `and` ↔ `or`
  * `unary_not` — removes logical negation (`not x` → `x`)
  * `arithmetic` — swaps `+` ↔ `-`
  * `return_value` — flips `return True` ↔ `return False` and empties non-empty returned lists/dicts
  * Automatically ignores `logger.*` / `logging.*` calls to prevent equivalent mutants.
* **Polyglot `tree-sitter` CST Mutator (JS / TS / C++):** Parses `.js`, `.jsx`, `.ts`, `.tsx`, `.cpp`, `.cc`, `.cxx`, `.hpp`, and `.h` directly from Python without external compiler plugins, supporting pre-start builds via `--build-cmd`.
* **Black-Box HTTP-Proxy Fault Mutator (`proxy-mutate`):** Sits between tests and any running REST API (Go, Node.js, C#, Java, Rust) to inject live response faults (`4xx -> 200`, `500`, missing JSON fields, `null` type corruption, empty `{}` payloads) without source code access.
* **Baseline Bug Triage:** Runs JUnit XML baseline verification before mutating, isolates tests failing on unmodified code into a separate defect section, and excludes only those tests from the mutation baseline so `Mutation Score` stays accurate.
* **OpenAPI Spec Chunking:** Splits large OpenAPI specifications into tag/prefix-grouped chunks (`max_endpoints_per_chunk`) to prevent LLM context overflow and merges generated tests via AST deduplication.
* **Mutation-Guided Refinement (`refine`) & A/B Comparison:** Feeds `unified_diff` patches of survived mutants back to the LLM to generate targeted regression tests, persists all runs in SQLite (`specmut_history.db`), and computes before/after `Mutation Score` deltas.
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
Open **`http://127.0.0.1:8080/`** to configure targets, stream mutations live, inspect `unified_diff` patches, generate missing tests for survived mutants, and compare A/B runs stored in SQLite.

---

## CLI Usage

### End-to-End Pipeline (`run`)
Generate tests from OpenAPI, run parallel AST mutations, and enforce a `Mutation Score` quality gate:
```bash
uv run specmut run \
  --spec tests/fixtures/sample_openapi.json \
  --target demo_app/main.py \
  --target demo_app/service.py \
  --app demo_app.main:app \
  --workers 4 \
  --mock-llm \
  --min-score 80
```

### Generate Tests Only (`generate`)
```bash
uv run specmut generate \
  --spec [http://127.0.0.1:8000/openapi.json](http://127.0.0.1:8000/openapi.json) \
  --out generated_tests/test_api_generated.py
```

### Mutate Python, TypeScript, or C++ Projects (`mutate`)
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

### Black-Box HTTP-Proxy Fault Testing (`proxy-mutate`)
Validate test suites against any language or closed binary via reverse proxy fault injection:
```bash
uv run specmut proxy-mutate \
  --spec [http://127.0.0.1:8000/openapi.json](http://127.0.0.1:8000/openapi.json) \
  --tests generated_tests/test_api_generated.py \
  --target-url [http://127.0.0.1:8000](http://127.0.0.1:8000)
```

### Close Coverage Gaps on Survived Mutants (`refine`)
```bash
uv run specmut refine \
  --report reports/report.json \
  --tests generated_tests/test_api_generated.py \
  --mock-llm
```

---

## HTTP Microservice API

When running `specmut serve`, the following REST & SSE endpoints are exposed alongside Swagger UI (`/docs`):

| Method | Endpoint | Description |
| :--- | :--- | :--- |
| `POST` | `/jobs/run` | Start a generation + mutation job (`sync: true` or background SSE) |
| `GET` | `/jobs/{job_id}/stream` | Stream live mutant evaluation events via Server-Sent Events |
| `POST` | `/jobs/{job_id}/refine` | Generate and append targeted tests for survived mutants |
| `POST` | `/jobs/{job_id}/rerun` | Re-run mutation campaign against the refined test suite |
| `GET` | `/jobs/compare/{base_id}/{target_id}` | Compute A/B `Mutation Score` delta and newly killed mutants |
| `GET` | `/jobs` | List persisted run history from SQLite (`specmut_history.db`) |
| `GET` | `/jobs/{job_id}` | Retrieve full job record, generated code, and Markdown report |

---

## LLM Configuration (`.env`)

SpecMut works with Ollama, vLLM, OpenRouter, or OpenAI-compatible endpoints:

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
uv run pytest tests/
```