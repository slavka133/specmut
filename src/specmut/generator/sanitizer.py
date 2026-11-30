import ast
import re

FENCED_BLOCK_RE = re.compile(r"```(?:python|py)?\s*\n(.*?)```", re.DOTALL | re.IGNORECASE)

FORBIDDEN_ROOT_MODULES = {"subprocess", "shutil", "ctypes", "socket"}
FORBIDDEN_CALL_NAMES = {"eval", "exec", "compile", "__import__"}
FORBIDDEN_ATTR_CALLS = {
    ("os", "system"),
    ("os", "popen"),
    ("os", "remove"),
    ("os", "unlink"),
    ("os", "rmdir"),
    ("shutil", "rmtree"),
    ("subprocess", "run"),
    ("subprocess", "Popen"),
    ("subprocess", "call"),
}


class CodeSanitizationError(Exception):
    pass


def extract_python_source(raw_text: str) -> str:
    stripped = raw_text.strip()
    if not stripped:
        raise CodeSanitizationError("LLM returned an empty response")

    matches = FENCED_BLOCK_RE.findall(stripped)
    if matches:
        longest_block = max(matches, key=len)
        return str(longest_block).strip()

    return stripped


def _check_import_node(node: ast.Import | ast.ImportFrom) -> None:
    if isinstance(node, ast.Import):
        for alias in node.names:
            if alias.name.split(".")[0] in FORBIDDEN_ROOT_MODULES:
                raise CodeSanitizationError(f"Forbidden import detected: {alias.name}")
    elif node.module and node.module.split(".")[0] in FORBIDDEN_ROOT_MODULES:
        raise CodeSanitizationError(f"Forbidden import detected: {node.module}")


def _check_call_node(node: ast.Call) -> None:
    if isinstance(node.func, ast.Name) and node.func.id in FORBIDDEN_CALL_NAMES:
        raise CodeSanitizationError(f"Forbidden builtin call detected: {node.func.id}")
    if (
        isinstance(node.func, ast.Attribute)
        and isinstance(node.func.value, ast.Name)
        and (node.func.value.id, node.func.attr) in FORBIDDEN_ATTR_CALLS
    ):
        raise CodeSanitizationError(
            f"Forbidden call detected: {node.func.value.id}.{node.func.attr}"
        )


def validate_ast_safety(tree: ast.AST) -> int:
    test_count = 0

    for node in ast.walk(tree):
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            _check_import_node(node)
        elif isinstance(node, ast.Call):
            _check_call_node(node)
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith(
            "test_"
        ):
            test_count += 1

    return test_count


def parse_and_validate_ast(
    raw_text: str,
    require_tests: bool = True,
) -> tuple[str, ast.Module, int]:
    source = extract_python_source(raw_text)
    try:
        tree = ast.parse(source)
    except SyntaxError as exc:
        raise CodeSanitizationError(f"SyntaxError at line {exc.lineno}: {exc.msg}") from exc

    test_count = validate_ast_safety(tree)
    if require_tests and test_count == 0:
        raise CodeSanitizationError("Generated file contains no `test_*` functions")

    return source, tree, test_count


def sanitize_generated_code(raw_text: str) -> tuple[str, int]:
    source, _, test_count = parse_and_validate_ast(raw_text, require_tests=True)
    return source + "\n", test_count
