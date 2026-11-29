# SpecMut — OpenAPI Test Generator & Mutation Validator

**SpecMut** is a CLI tool, FastAPI microservice, and real-time Web Console that generates negative and boundary API tests (`pytest` + `httpx`) from any OpenAPI 3.x specification and **proves test suite quality using AST and HTTP-Proxy mutation testing**.

> **The Problem:** AI coding assistants generate backend endpoints and tests in seconds, yet LLM-written tests overwhelmingly cover only the "happy path" (`HTTP 200/201`). Validation gaps, off-by-one boundaries, and missing authorization checks slip into production with 100% test pass rates.
>
> **The Solution:** SpecMut generates adversarial test suites from `openapi.json`, injects systematic faults into Python source ASTs or live HTTP traffic, isolates real baseline bugs from mutation runs, and closes remaining coverage gaps via mutation-guided test refinement.

---

## Architecture

```mermaid
flowchart LR
    A[openapi.json<br/>URL or File] --> B[OpenAPI 3.x Parser<br/>$ref & Constraint Resolver]
    B --> C[Test Generator<br/>OpenAI-compatible / Ollama / Mock]
    C --> D[AST Sanitizer & Refiner<br/>Syntax & Safety Validation]
    D --> E[Generated Pytest Suite<br/>pytest + httpx]

    F[Target Python Service] --> G1[AST Mutation Engine<br/>7 Backend Fault Operators]
    G1 --> H1[Parallel Sandbox Runner<br/>Baseline Bug Triage + Workers]

    I[Any REST Service<br/>Go / Node.js / C# / Java] --> G2[HTTP-Proxy Fault Mutator<br/>Live Traffic & Contract Faults]
    G2 --> H2[Reverse Proxy Runner]

    E --> H1
    E --> H2
    H1 --> J[Web Console SSE / CLI / JSON & MD Reports]
    H2 --> J
```

---

## Key Capabilities

* **7 Python AST Mutation Operators:** `status_code` (`4xx -> 200`), `guard_removal` (`if ...: raise -> pass`), `boundary_cmp` (`>= <-> >`, `== <-> !=`), `bool_logic` (`and <-> or`), `unary_not` (`not x -> x`), `arithmetic` (`+ <-> -`), and `return_value` (`True <-> False`, empty collections), with automatic exclusion of `logger.*` statements.
* **Baseline Bug Triage:** Automatically detects tests failing on unmodified code, reports them separately as real defects, and excludes only those tests from the mutation baseline so `Mutation Score` stays accurate.
* **Parallel Sandbox Execution & Custom Commands:** Runs isolated sandboxes concurrently (`--workers`) and supports arbitrary server launch commands (`--run-cmd`) beyond `uvicorn`.
* **Language-Agnostic HTTP-Proxy Fault Mutator (`proxy-mutate`):** Sits between tests and any REST API (Go, Node.js, C#, Java, Rust) to inject network/contract faults (`4xx -> 200`, `500`, missing JSON fields, corrupted field types, empty `{}` bodies) without source code access.
* **Mutation-Guided Test Refinement (`refine`):** Feeds `unified_diff` patches of survived mutants back into the LLM to synthesize targeted regression tests and appends them after AST validation.
* **Built-in Web Console:** Dark/Light theme, RU/EN localization, live Server-Sent Events (SSE) progress streaming, operator breakdown bars, and interactive diff inspector.

---

## Quickstart

### 1. Install dependencies with `uv`
```bash
git clone [https://github.com/](https://github.com/)<your-username>/specmut.git
cd specmut
uv sync
cp .env.example .env
```

### 2. Launch the Web Console
```bash
uv run specmut serve --port 8080
```
Open **`http://127.0.0.1:8080/`** to configure targets, stream AST mutations in real time, inspect diffs, and generate missing tests for survived mutants.

### 3. Run End-to-End CLI Pipeline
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

### 4. Close Coverage Gaps on Survived Mutants
```bash
uv run specmut refine \
  --report reports/report.json \
  --tests generated_tests/test_api_generated.py \
  --mock-llm
```

### 5. Black-Box HTTP-Proxy Mutation Testing (Any Language)
```bash
uv run specmut proxy-mutate \
  --spec [http://127.0.0.1:8000/openapi.json](http://127.0.0.1:8000/openapi.json) \
  --tests generated_tests/test_api_generated.py \
  --target-url [http://127.0.0.1:8000](http://127.0.0.1:8000)
```

---

## Running with Docker Compose

```bash
docker compose up --build -d
```
Web Console & Swagger API docs will be available at **`http://127.0.0.1:8080/`** and **`http://127.0.0.1:8080/docs`**.

---

## Development & Quality Checks

```bash
uv run ruff check src demo_app tests
uv run mypy src
uv run pytest tests/
```