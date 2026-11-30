import difflib
from dataclasses import dataclass
from pathlib import Path

import tree_sitter_cpp
import tree_sitter_javascript
import tree_sitter_typescript
from tree_sitter import Language, Node, Parser

POLYGLOT_EXTENSIONS = {".js", ".jsx", ".ts", ".tsx", ".cpp", ".cc", ".cxx", ".hpp", ".h"}

MUTABLE_HTTP_STATUSES = {201, 400, 401, 403, 404, 409, 422}

CLI_BOOTSTRAP_TOKENS = (
    b"process.argv",
    b"process.env",
    b"argv[",
    b"argv.",
    b"argc",
)

BINARY_OP_SWAPS: dict[str, tuple[str, str]] = {
    ">=": (">", ">= -> >"),
    ">": (">=", "> -> >="),
    "<=": ("<", "<= -> <"),
    "<": ("<=", "< -> <="),
    "===": ("!==", "=== -> !=="),
    "!==": ("===", "!== -> ==="),
    "==": ("!=", "== -> !="),
    "!=": ("==", "!= -> =="),
    "&&": ("||", "&& -> ||"),
    "||": ("&&", "|| -> &&"),
}


@dataclass(frozen=True)
class PolyglotSite:
    operator: str
    description: str
    lineno: int
    start_byte: int
    end_byte: int
    replacement: bytes


def _get_language_for_ext(ext: str) -> Language:
    lower = ext.lower()
    if lower in {".js", ".jsx"}:
        return Language(tree_sitter_javascript.language())
    if lower == ".ts":
        return Language(tree_sitter_typescript.language_typescript())
    if lower == ".tsx":
        return Language(tree_sitter_typescript.language_tsx())
    return Language(tree_sitter_cpp.language())


def _is_string_node(node: Node | None) -> bool:
    if node is None:
        return False
    return node.type in {
        "string",
        "template_string",
        "string_literal",
        "raw_string_literal",
        "char_literal",
    }


def _is_bootstrap_line(source_lines: list[bytes], lineno: int) -> bool:
    if lineno < 1 or lineno > len(source_lines):
        return False
    line = source_lines[lineno - 1]
    return any(token in line for token in CLI_BOOTSTRAP_TOKENS)


def _walk_nodes(root: Node) -> list[Node]:
    nodes: list[Node] = []
    stack: list[Node] = [root]
    while stack:
        curr = stack.pop()
        nodes.append(curr)
        for child in reversed(curr.children):
            stack.append(child)
    return nodes


def _inspect_binary_node(node: Node, source_bytes: bytes, lineno: int) -> PolyglotSite | None:
    if node.type not in {"binary_expression", "logical_expression"} or len(node.children) != 3:
        return None

    left_node, op_node, right_node = node.children
    op_text = source_bytes[op_node.start_byte : op_node.end_byte].decode("utf-8", errors="ignore")

    if op_text in BINARY_OP_SWAPS:
        new_op, label = BINARY_OP_SWAPS[op_text]
        category = "bool_logic" if op_text in {"&&", "||"} else "boundary_cmp"
        return PolyglotSite(
            operator=category,
            description=f"Mutate operator ({label})",
            lineno=lineno,
            start_byte=op_node.start_byte,
            end_byte=op_node.end_byte,
            replacement=new_op.encode("utf-8"),
        )

    if op_text in {"+", "-"} and not (_is_string_node(left_node) or _is_string_node(right_node)):
        new_op = "-" if op_text == "+" else "+"
        return PolyglotSite(
            operator="arithmetic",
            description=f"Mutate arithmetic operator ({op_text} -> {new_op})",
            lineno=lineno,
            start_byte=op_node.start_byte,
            end_byte=op_node.end_byte,
            replacement=new_op.encode("utf-8"),
        )

    return None


def _inspect_unary_or_return_node(
    node: Node,
    source_bytes: bytes,
    lineno: int,
) -> PolyglotSite | None:
    if node.type == "unary_expression" and len(node.children) >= 2:
        op_node = node.children[0]
        op_text = source_bytes[op_node.start_byte : op_node.end_byte].decode(
            "utf-8", errors="ignore"
        )
        if op_text == "!":
            return PolyglotSite(
                operator="unary_not",
                description="Remove '!' logical negation",
                lineno=lineno,
                start_byte=op_node.start_byte,
                end_byte=op_node.end_byte,
                replacement=b"",
            )

    if node.type == "return_statement":
        for child in node.children:
            if child.type in {"true", "false"}:
                flipped = "false" if child.type == "true" else "true"
                return PolyglotSite(
                    operator="return_value",
                    description=f"Flip return {child.type} -> {flipped}",
                    lineno=lineno,
                    start_byte=child.start_byte,
                    end_byte=child.end_byte,
                    replacement=flipped.encode("utf-8"),
                )

    return None


def _inspect_status_literal_node(
    node: Node,
    source_bytes: bytes,
    lineno: int,
) -> PolyglotSite | None:
    if node.type not in {"number", "number_literal"}:
        return None

    raw_num = source_bytes[node.start_byte : node.end_byte].decode("utf-8", errors="ignore")
    if raw_num.isdigit() and int(raw_num) in MUTABLE_HTTP_STATUSES:
        return PolyglotSite(
            operator="status_code",
            description=f"Replace HTTP status literal {raw_num} with 200",
            lineno=lineno,
            start_byte=node.start_byte,
            end_byte=node.end_byte,
            replacement=b"200",
        )
    return None


def discover_polyglot_sites(source_bytes: bytes, ext: str) -> list[PolyglotSite]:
    language = _get_language_for_ext(ext)
    parser = Parser(language)
    tree = parser.parse(source_bytes)
    source_lines = source_bytes.splitlines()
    sites: list[PolyglotSite] = []

    for node in _walk_nodes(tree.root_node):
        lineno = node.start_point[0] + 1
        if _is_bootstrap_line(source_lines, lineno):
            continue

        site = (
            _inspect_binary_node(node, source_bytes, lineno)
            or _inspect_unary_or_return_node(node, source_bytes, lineno)
            or _inspect_status_literal_node(node, source_bytes, lineno)
        )
        if site is not None:
            sites.append(site)

    return sites


def build_polyglot_mutations(
    file_path: Path,
    rel_path: str,
    start_counter: int,
) -> list[tuple[str, str, str, str, int, str, str]]:
    """Returns tuples of (mutant_id, rel_path, operator, desc, lineno, mutated_src, diff)."""
    raw_text = file_path.read_text(encoding="utf-8")
    source_bytes = raw_text.encode("utf-8")
    sites = discover_polyglot_sites(source_bytes, file_path.suffix)

    results: list[tuple[str, str, str, str, int, str, str]] = []
    counter = start_counter

    for site in sites:
        mutated_bytes = (
            source_bytes[: site.start_byte] + site.replacement + source_bytes[site.end_byte :]
        )
        mutated_source = mutated_bytes.decode("utf-8", errors="replace")
        if mutated_source == raw_text:
            continue

        mutant_id = f"MUT-{counter:03d}"
        counter += 1

        diff_lines = list(
            difflib.unified_diff(
                raw_text.splitlines(),
                mutated_source.splitlines(),
                fromfile=f"a/{rel_path}",
                tofile=f"b/{rel_path}",
                lineterm="",
                n=2,
            )
        )
        results.append(
            (
                mutant_id,
                rel_path,
                site.operator,
                site.description,
                site.lineno,
                mutated_source,
                "\n".join(diff_lines),
            )
        )

    return results
