import ast
import copy
import difflib
from pathlib import Path

from pydantic import BaseModel

from specmut.mutator.operators import apply_mutation_site, discover_mutation_sites
from specmut.mutator.polyglot import POLYGLOT_EXTENSIONS, build_polyglot_mutations

SUPPORTED_EXTENSIONS = {".py", *POLYGLOT_EXTENSIONS}


class MutantSpec(BaseModel):
    mutant_id: str
    relative_file: str
    operator: str
    description: str
    lineno: int
    mutated_source: str
    diff: str


class MutationEngine:
    def __init__(self, project_root: Path) -> None:
        self.project_root = project_root.resolve()

    def _collect_source_files(self, targets: list[Path]) -> list[Path]:
        files: list[Path] = []
        for target in targets:
            resolved = target if target.is_absolute() else (self.project_root / target)
            resolved = resolved.resolve()
            if resolved.is_file() and resolved.suffix.lower() in SUPPORTED_EXTENSIONS:
                files.append(resolved)
            elif resolved.is_dir():
                for candidate in sorted(resolved.rglob("*")):
                    if (
                        candidate.is_file()
                        and candidate.suffix.lower() in SUPPORTED_EXTENSIONS
                        and not candidate.name.startswith("test_")
                        and "node_modules" not in candidate.parts
                        and ".venv" not in candidate.parts
                    ):
                        files.append(candidate)
        seen: set[Path] = set()
        unique: list[Path] = []
        for f in files:
            if f not in seen:
                seen.add(f)
                unique.append(f)
        return unique

    def generate_mutants(self, targets: list[Path]) -> list[MutantSpec]:
        source_files = self._collect_source_files(targets)
        mutants: list[MutantSpec] = []
        counter = 1

        for file_path in source_files:
            try:
                rel_path = file_path.relative_to(self.project_root).as_posix()
            except ValueError:
                rel_path = file_path.name

            if file_path.suffix.lower() in POLYGLOT_EXTENSIONS:
                poly_items = build_polyglot_mutations(file_path, rel_path, counter)
                for m_id, r_path, op, desc, lineno, m_src, diff_str in poly_items:
                    counter += 1
                    mutants.append(
                        MutantSpec(
                            mutant_id=m_id,
                            relative_file=r_path,
                            operator=op,
                            description=desc,
                            lineno=lineno,
                            mutated_source=m_src,
                            diff=diff_str,
                        )
                    )
                continue

            original_source = file_path.read_text(encoding="utf-8")
            base_tree = ast.parse(original_source, filename=rel_path)
            canonical_original = ast.unparse(base_tree)
            sites = discover_mutation_sites(base_tree)

            for site in sites:
                mutated_tree = copy.deepcopy(base_tree)
                apply_mutation_site(mutated_tree, site)
                mutated_source = ast.unparse(mutated_tree)

                if mutated_source == canonical_original:
                    continue

                mutant_id = f"MUT-{counter:03d}"
                counter += 1

                diff_lines = list(
                    difflib.unified_diff(
                        canonical_original.splitlines(),
                        mutated_source.splitlines(),
                        fromfile=f"a/{rel_path}",
                        tofile=f"b/{rel_path}",
                        lineterm="",
                        n=2,
                    )
                )

                mutants.append(
                    MutantSpec(
                        mutant_id=mutant_id,
                        relative_file=rel_path,
                        operator=site.operator,
                        description=site.description,
                        lineno=site.lineno,
                        mutated_source=mutated_source + "\n",
                        diff="\n".join(diff_lines),
                    )
                )

        return mutants
