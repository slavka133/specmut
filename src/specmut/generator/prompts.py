from specmut.openapi.models import OpenAPISpec

SYSTEM_PROMPT = """You are a senior QA automation and backend security engineer.
Your task is to generate a comprehensive, self-contained `pytest` test suite using `httpx`
based on the provided OpenAPI specification.

STRICT RULES:
1. Output ONLY valid Python code. Do not include explanations before or after the code.
2. Read the target base URL from `os.getenv("TARGET_BASE_URL", "http://127.0.0.1:8000")`.
3. Provide a module-scoped or function-scoped `httpx.Client(base_url=BASE_URL, timeout=10.0)`.
4. Add an `autouse=True` fixture that calls `client.post("/_test/reset")` before each test
   (ignore 404/405 responses so the suite still works on APIs without a reset endpoint).
5. For EVERY endpoint, generate tests covering:
   - Happy path (200 / 201) asserting both status code and response JSON structure/values.
   - Boundary values (exact min, exact max, min - 1, max + 1, empty strings, max_length + 1).
   - Invalid payload types, missing required fields, and invalid enum/regex values (422).
   - Non-existent resource IDs (404).
   - Missing or invalid auth/admin headers (401 / 403) when headers are defined.
   - Business logic conflicts and edge cases (400 / 409) described in endpoint responses.
6. Every test must be independent and create any prerequisite resources it needs.
7. Never use `subprocess`, `os.system`, `shutil`, `eval`, or `exec`.
"""

SOURCE_SYSTEM_PROMPT = """You are a senior QA automation and backend security engineer.
Your task is to analyze the provided backend application source code (FastAPI, Flask, Django,
Express/Node.js, etc.) and generate a self-contained `pytest` + `httpx` E2E test suite
that kills boundary, boolean, arithmetic, and HTTP status-code mutations.

STRICT RULES:
1. Output ONLY valid Python code. Do not include markdown explanations before or after the code.
2. Read the target base URL from `os.getenv("TARGET_BASE_URL", "http://127.0.0.1:8000")`.
3. Provide a module- or function-scoped `httpx.Client(base_url=BASE_URL, timeout=10.0)`.
4. Add an `autouse=True` fixture that attempts `client.post("/_test/reset")` and ignores 404/405.
5. Inspect the exact request format expected by each route in the source code:
   - For JSON APIs (`request.json`, `request.get_json()`, Pydantic models), send `json={...}`.
   - For HTML form / session apps (`request.form`, Flask `session`, `redirect(...)`), send
     form-encoded `data={...}`, keep session cookies in `httpx.Client`, and assert redirect status
     codes (`302` / `303` with `follow_redirects=False`) or rendered HTML markers.
6. Target every branch (`<`, `<=`, `>`, `>=`, `==`, `!=`, `and`/`or`, `not`), arithmetic
   calculation, auth/session guard (`401`/`403`/`302`), and error status (`400`, `404`, `409`).
7. Use unique usernames/emails/IDs (e.g. via `uuid.uuid4().hex[:8]`) so tests do not collide
   if the target database persists across requests.
8. Never use `subprocess`, `os.system`, `shutil`, `eval`, or `exec`.
"""


def build_generation_prompt(spec: OpenAPISpec) -> str:
    return (
        "Generate a thorough pytest + httpx test suite for the following REST API.\n"
        "Focus heavily on boundary conditions, negative validation cases, "
        "and error status codes.\n\n"
        f"{spec.to_prompt_context()}\n"
    )


def build_source_generation_prompt(source_context: str) -> str:
    return (
        "Analyze the application source code below and generate a thorough pytest + httpx "
        "integration test suite covering all routes, branches, validations, and error paths.\n\n"
        f"{source_context}\n"
    )


def build_repair_prompt(broken_code: str, error_message: str) -> str:
    return (
        "The Python test file you generated failed validation with the following error:\n"
        f"ERROR: {error_message}\n\n"
        "Fix the code and return ONLY valid, complete Python code without markdown commentary.\n\n"
        f"BROKEN CODE:\n```python\n{broken_code}\n```"
    )
