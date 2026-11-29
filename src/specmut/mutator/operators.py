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


def discover_mutation_sites(tree: ast.Module) -> list[MutationSite]:
    sites: list[MutationSite] = []

    for idx, node in enumerate(ast.walk(tree)):
        lineno = getattr(node, "lineno", 0)

        # 1. FastAPI status.HTTP_4XX / HTTP_201_CREATED -> HTTP_200_OK
        if (
            isinstance(node, ast.Attribute)
            and isinstance(node.value, ast.Name)
            and node.value.id == "status"
            and node.attr in MUTABLE_STATUS_ATTRS
        ):
            sites.append(
                MutationSite(
                    operator="status_code",
                    description=f"Replace status.{node.attr} with status.HTTP_200_OK",
                    lineno=lineno,
                    node_index=idx,
                )
            )

        # 2. Numeric status_code=404 -> status_code=200
        elif (
            isinstance(node, ast.keyword)
            and node.arg == "status_code"
            and isinstance(node.value, ast.Constant)
            and isinstance(node.value.value, int)
            and node.value.value in MUTABLE_STATUS_CODES
        ):
            sites.append(
                MutationSite(
                    operator="status_code",
                    description=f"Replace status_code={node.value.value} with 200",
                    lineno=lineno,
                    node_index=idx,
                )
            )

        # 3. Guard removal: `if <cond>: raise ...` -> `if <cond>: pass`
        elif (
            isinstance(node, ast.If)
            and not node.orelse
            and len(node.body) == 1
            and isinstance(node.body[0], ast.Raise)
        ):
            cond_src = ast.unparse(node.test)
            sites.append(
                MutationSite(
                    operator="guard_removal",
                    description=f"Remove guard raise when ({cond_src})",
                    lineno=lineno,
                    node_index=idx,
                )
            )

        # 4. Boundary & equality comparisons
        elif isinstance(node, ast.Compare) and len(node.ops) == 1:
            op_type = type(node.ops[0])
            if op_type in COMPARISON_SWAPS:
                _, label = COMPARISON_SWAPS[op_type]
                sites.append(
                    MutationSite(
                        operator="boundary_cmp",
                        description=f"Mutate comparison ({label})",
                        lineno=lineno,
                        node_index=idx,
                    )
                )

        # 5. Boolean logic: `and` <-> `or`
        elif isinstance(node, ast.BoolOp) and isinstance(node.op, (ast.And, ast.Or)):
            label = "and -> or" if isinstance(node.op, ast.And) else "or -> and"
            sites.append(
                MutationSite(
                    operator="bool_logic",
                    description=f"Mutate boolean operator ({label})",
                    lineno=lineno,
                    node_index=idx,
                )
            )

        # 6. Arithmetic operators: `+` <-> `-`
        elif isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Add, ast.Sub)):
            label = "+ -> -" if isinstance(node.op, ast.Add) else "- -> +"
            sites.append(
                MutationSite(
                    operator="arithmetic",
                    description=f"Mutate arithmetic operator ({label})",
                    lineno=lineno,
                    node_index=idx,
                )
            )

    return sites


def apply_mutation_site(tree: ast.Module, site: MutationSite) -> None:
    nodes = list(ast.walk(tree))
    target = nodes[site.node_index]

    if site.operator == "status_code":
        if isinstance(target, ast.Attribute):
            target.attr = "HTTP_200_OK"
        elif isinstance(target, ast.keyword):
            target.value = ast.Constant(value=200)

    elif site.operator == "guard_removal" and isinstance(target, ast.If):
        target.body = [ast.Pass()]

    elif site.operator == "boundary_cmp" and isinstance(target, ast.Compare):
        op_type = type(target.ops[0])
        new_op_cls, _ = COMPARISON_SWAPS[op_type]
        target.ops = [new_op_cls()]

    elif site.operator == "bool_logic" and isinstance(target, ast.BoolOp):
        target.op = ast.Or() if isinstance(target.op, ast.And) else ast.And()

    elif site.operator == "arithmetic" and isinstance(target, ast.BinOp):
        target.op = ast.Sub() if isinstance(target.op, ast.Add) else ast.Add()

    ast.fix_missing_locations(tree)
