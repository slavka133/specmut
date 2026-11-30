import ast
from dataclasses import dataclass

MUTABLE_STATUS_ATTRS = {
    "HTTP_201_CREATED",
    "HTTP_400_BAD_REQUEST",
    "HTTP_401_UNAUTHORIZED",
    "HTTP_403_FORBIDDEN",
    "HTTP_404_NOT_FOUND",
    "HTTP_409_CONFLICT",
    "HTTP_422_UNPROCESSABLE_ENTITY",
}

MUTABLE_STATUS_CODES = {201, 400, 401, 403, 404, 409, 422}

LOGGER_NAMES = {"logger", "logging", "log"}

COMPARISON_SWAPS: dict[type[ast.cmpop], tuple[type[ast.cmpop], str]] = {
    ast.GtE: (ast.Gt, ">= -> >"),
    ast.Gt: (ast.GtE, "> -> >="),
    ast.LtE: (ast.Lt, "<= -> <"),
    ast.Lt: (ast.LtE, "< -> <="),
    ast.Eq: (ast.NotEq, "== -> !="),
    ast.NotEq: (ast.Eq, "!= -> =="),
    ast.Is: (ast.IsNot, "is -> is not"),
    ast.IsNot: (ast.Is, "is not -> is"),
}


@dataclass(frozen=True)
class MutationSite:
    operator: str
    description: str
    lineno: int
    node_index: int


def _collect_logger_node_ids(tree: ast.Module) -> set[int]:
    ignored: set[int] = set()
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and isinstance(node.func.value, ast.Name)
            and node.func.value.id in LOGGER_NAMES
        ):
            for child in ast.walk(node):
                ignored.add(id(child))
    return ignored


def _inspect_status_site(node: ast.AST, lineno: int, idx: int) -> MutationSite | None:
    if (
        isinstance(node, ast.Attribute)
        and isinstance(node.value, ast.Name)
        and node.value.id == "status"
        and node.attr in MUTABLE_STATUS_ATTRS
    ):
        return MutationSite(
            operator="status_code",
            description=f"Replace status.{node.attr} with status.HTTP_200_OK",
            lineno=lineno,
            node_index=idx,
        )

    if (
        isinstance(node, ast.keyword)
        and node.arg == "status_code"
        and isinstance(node.value, ast.Constant)
        and isinstance(node.value.value, int)
        and node.value.value in MUTABLE_STATUS_CODES
    ):
        return MutationSite(
            operator="status_code",
            description=f"Replace status_code={node.value.value} with 200",
            lineno=lineno,
            node_index=idx,
        )

    return None


def _inspect_expression_site(node: ast.AST, lineno: int, idx: int) -> MutationSite | None:
    if (
        isinstance(node, ast.If)
        and not node.orelse
        and len(node.body) == 1
        and isinstance(node.body[0], ast.Raise)
    ):
        return MutationSite(
            operator="guard_removal",
            description=f"Remove guard raise when ({ast.unparse(node.test)})",
            lineno=lineno,
            node_index=idx,
        )

    if isinstance(node, ast.Compare) and len(node.ops) == 1:
        op_type = type(node.ops[0])
        if op_type in COMPARISON_SWAPS:
            _, label = COMPARISON_SWAPS[op_type]
            return MutationSite(
                operator="boundary_cmp",
                description=f"Mutate comparison ({label})",
                lineno=lineno,
                node_index=idx,
            )

    if isinstance(node, ast.BoolOp) and isinstance(node.op, (ast.And, ast.Or)):
        label = "and -> or" if isinstance(node.op, ast.And) else "or -> and"
        return MutationSite(
            operator="bool_logic",
            description=f"Mutate boolean operator ({label})",
            lineno=lineno,
            node_index=idx,
        )

    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
        return MutationSite(
            operator="unary_not",
            description=f"Remove 'not' negation in (not {ast.unparse(node.operand)})",
            lineno=lineno,
            node_index=idx,
        )

    if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Add, ast.Sub)):
        label = "+ -> -" if isinstance(node.op, ast.Add) else "- -> +"
        return MutationSite(
            operator="arithmetic",
            description=f"Mutate arithmetic operator ({label})",
            lineno=lineno,
            node_index=idx,
        )

    return None


def _inspect_return_site(node: ast.AST, lineno: int, idx: int) -> MutationSite | None:
    if not isinstance(node, ast.Return) or node.value is None:
        return None

    val = node.value
    if isinstance(val, ast.Constant) and isinstance(val.value, bool):
        return MutationSite(
            operator="return_value",
            description=f"Flip return {val.value} -> {not val.value}",
            lineno=lineno,
            node_index=idx,
        )
    if isinstance(val, ast.List) and len(val.elts) > 0:
        return MutationSite(
            operator="return_value",
            description="Replace returned list with empty list []",
            lineno=lineno,
            node_index=idx,
        )
    if isinstance(val, ast.Dict) and len(val.keys) > 0:
        return MutationSite(
            operator="return_value",
            description="Replace returned dict with empty dict {}",
            lineno=lineno,
            node_index=idx,
        )
    return None


def _inspect_node(node: ast.AST, idx: int) -> MutationSite | None:
    lineno = getattr(node, "lineno", 0)
    return (
        _inspect_status_site(node, lineno, idx)
        or _inspect_expression_site(node, lineno, idx)
        or _inspect_return_site(node, lineno, idx)
    )


def discover_mutation_sites(tree: ast.Module) -> list[MutationSite]:
    sites: list[MutationSite] = []
    ignored_ids = _collect_logger_node_ids(tree)

    for idx, node in enumerate(ast.walk(tree)):
        if id(node) in ignored_ids:
            continue
        site = _inspect_node(node, idx)
        if site is not None:
            sites.append(site)

    return sites


def _remove_unary_not(tree: ast.Module, target: ast.UnaryOp) -> None:
    for parent in ast.walk(tree):
        for field, value in ast.iter_fields(parent):
            if value is target:
                setattr(parent, field, target.operand)
                return
            if isinstance(value, list) and target in value:
                value[value.index(target)] = target.operand
                return


def _apply_status_mutation(target: ast.AST) -> None:
    if isinstance(target, ast.Attribute):
        target.attr = "HTTP_200_OK"
    elif isinstance(target, ast.keyword):
        target.value = ast.Constant(value=200)


def _apply_return_mutation(target: ast.Return) -> None:
    if isinstance(target.value, ast.Constant) and isinstance(target.value.value, bool):
        target.value = ast.Constant(value=not target.value.value)
    elif isinstance(target.value, ast.List):
        target.value = ast.List(elts=[], ctx=ast.Load())
    elif isinstance(target.value, ast.Dict):
        target.value = ast.Dict(keys=[], values=[])


def apply_mutation_site(tree: ast.Module, site: MutationSite) -> None:
    nodes = list(ast.walk(tree))
    target = nodes[site.node_index]

    if site.operator == "status_code":
        _apply_status_mutation(target)
    elif site.operator == "guard_removal" and isinstance(target, ast.If):
        target.body = [ast.Pass()]
    elif site.operator == "boundary_cmp" and isinstance(target, ast.Compare):
        new_op_cls, _ = COMPARISON_SWAPS[type(target.ops[0])]
        target.ops = [new_op_cls()]
    elif site.operator == "bool_logic" and isinstance(target, ast.BoolOp):
        target.op = ast.Or() if isinstance(target.op, ast.And) else ast.And()
    elif site.operator == "unary_not" and isinstance(target, ast.UnaryOp):
        _remove_unary_not(tree, target)
    elif site.operator == "arithmetic" and isinstance(target, ast.BinOp):
        target.op = ast.Sub() if isinstance(target.op, ast.Add) else ast.Add()
    elif site.operator == "return_value" and isinstance(target, ast.Return):
        _apply_return_mutation(target)

    ast.fix_missing_locations(tree)
