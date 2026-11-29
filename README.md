# SpecMut — LLM OpenAPI Test Generator & AST Mutation Validator

**SpecMut** is a CLI tool and FastAPI microservice that generates negative and boundary API tests (`pytest` + `httpx`) from any OpenAPI 3.x specification and **proves the quality of those tests using AST-based mutation testing**.

> **The Problem:** AI coding assistants generate thousands of lines of backend code and tests in seconds, yet LLM-written tests overwhelmingly cover only the "happy path" (`HTTP 200/201`). Validation gaps, off-by-one boundaries, and missing authorization checks slip into production with 100% test pass rates.
>
> **The Solution:** SpecMut generates adversarial test suites from `openapi.json`, then systematically injects faults into your Python endpoints (`status_code` swaps, guard removals, boundary shifts) inside isolated sandboxes to compute a real **Mutation Score**.

---

## Architecture

```mermaid
flowchart LR
    A[openapi.json<br/>URL or File] --> B[OpenAPI 3.x Parser<br/>$ref & Constraint Resolver]
    B --> C[LLM Test Generator<br/>OpenAI-compatible / Ollama / Mock]
    C --> D[AST Sanitizer & Retry Loop<br/>Syntax & Safety Validation]
    D --> E[Generated Pytest Suite<br/>pytest + httpx]

    F[Target Python Service<br/>FastAPI Routes & Logic] --> G[AST Mutation Engine<br/>5 Backend Fault Operators]
    G --> H[Isolated Sandbox Runner<br/>Temp Copy + Ephemeral Uvicorn]
    E --> H
    H --> I[Quality Gate & Reports<br/>Rich CLI / JSON / Markdown]
```

---

## AST Mutation Operators

SpecMut never modifies source files in place. Every mutant is synthesized via Python's `ast` module and evaluated in an isolated temporary workspace:

| Operator | Transformation | Bug Class Simulated |
| :--- | :--- | :--- |
| `status_code` | `HTTP_400/403/404/409/422` → `HTTP_200_OK` | Endpoint returns `200 OK` instead of rejecting invalid requests |
| `guard_removal` | `if <cond>: raise ...` → `if <cond>: pass` | Forgotten permission check or skipped domain invariant |
| `boundary_cmp` | `>=` ↔ `>`, `<=` ↔ `<`, `==` ↔ `!=` | Off-by-one threshold and limit errors |
| `bool_logic` | `and` ↔ `or` | Broken compound validation conditions |
| `arithmetic` | `+` ↔ `-` | Incorrect balance, fee, or counter calculations |

---

## Benchmark: Happy-Path Tests vs. SpecMut

Running both suites against the included `demo_app` (Wallet & Transfers API with 35 AST mutation points across `main.py` and `service.py`):

| Test Suite Strategy | Tests | Killed Mutants | Survived Mutants | Mutation Score | Quality Gate (`>= 80%`) |
| :--- | ---: | ---: | ---: | ---: | :---: |
| **Naive Happy-Path Suite** (`200/201` only) | 6 | 11 | 24 | **31.43%** | FAIL |
| **SpecMut Adversarial Suite** (boundaries, auth, `4xx`) | 9 | 31 | 4 | **88.57%** | PASS |

---

## Quickstart (Local)

### 1. Install dependencies with `uv`
```bash
git clone [https://github.com/](https://github.com/)<your-username>/specmut.git
cd specmut
uv sync
cp .env.example .env
```

### 2. Generate tests from an OpenAPI spec
Using an OpenAI-compatible LLM (Ollama, OpenRouter, DeepSeek, Groq configured in `.env`):
```bash
uv run specmut generate --spec [http://127.0.0.1:8000/openapi.json](http://127.0.0.1:8000/openapi.json) --out generated_tests/test_api.py
```

Or run completely offline with the built-in deterministic mock generator:
```bash
uv run specmut generate --spec tests/fixtures/sample_openapi.json --mock-llm --out generated_tests/test_demo.py
```

### 3. Run full end-to-end pipeline (Generate + Mutate + Quality Gate)
```bash
uv run specmut run \
  --spec tests/fixtures/sample_openapi.json \
  --target demo_app/main.py \
  --target demo_app/service.py \
  --app demo_app.main:app \
  --mock-llm \
  --min-score 80
```
Reports are saved automatically to `reports/report.json` and `reports/report.md` with unified diffs for every survived mutant.

---

## Running with Docker Compose

Start both the demo API (`:8000`) and the SpecMut microservice (`:8080`):

```bash
docker compose up --build -d
```

Trigger a validation job via HTTP:

```bash
curl -X POST [http://127.0.0.1:8080/jobs/run](http://127.0.0.1:8080/jobs/run) \
  -H "Content-Type: application/json" \
  -d '{
    "spec_source": "http://demo-api:8000/openapi.json",
    "target_paths": ["demo_app/main.py", "demo_app/service.py"],
    "app_import": "demo_app.main:app",
    "mock_llm": true,
    "min_score": 80.0
  }'
```

Interactive Swagger docs are available at `http://127.0.0.1:8080/docs`.

---

## Development & Checks

```bash
uv run ruff check src demo_app tests
uv run mypy src
uv run pytest tests/
```