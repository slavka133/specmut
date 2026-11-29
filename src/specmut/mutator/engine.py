import ast
import copy
import difflib
from pathlib import Path

from pydantic import BaseModel

from specmut.mutator.operators import apply_mutation_site, discover_mutation_sites


class MutantSpec(BaseModel):
    mutant_id: str
    relative_file: str
    operator: str
    description: str
    lineno: int
    diff: str
    mutated_source: str


class MutationEngine:
    def __init__(self, project_root: Path) -> None:
        self.project_root = project_root.resolve()

    def collect_python_files(self, target_paths: list[Path]) -> list[Path]:
        files: list[Path] = []
        for raw_path in target_paths:
            resolved = (
                raw_path if raw_path.is_absolute() else (self.project_root / raw_path)
            ).resolve()
            if resolved.is_file() and resolved.suffix == ".py":
                files.append(resolved)
            elif resolved.is_dir():
                for py_file in sorted(resolved.rglob("*.py")):
                    if py_file.name != "__init__.py" and "__pycache__" not in py_file.parts:
                        files.append(py_file)
        return files

    def generate_mutants_for_file(self, file_path: Path, start_index: int = 1) -> list[MutantSpec]:
        resolved = (
            file_path if file_path.is_absolute() else (self.project_root / file_path)
        ).resolve()
        rel_path = resolved.relative_to(self.project_root).as_posix()
        raw_source = resolved.read_text(encoding="utf-8")
        base_tree = ast.parse(raw_source, filename=rel_path)
        baseline_normalized = ast.unparse(base_tree) + "\n"

        sites = discover_mutation_sites(base_tree)
        mutants: list[MutantSpec] = []

        for offset, site in enumerate(sites):
            cloned_tree = copy.deepcopy(base_tree)
            apply_mutation_site(cloned_tree, site)
            mutated_source = ast.unparse(cloned_tree) + "\n"

            diff_lines = difflib.unified_diff(
                baseline_normalized.splitlines(),
                mutated_source.splitlines(),
                fromfile=f"a/{rel_path}",
                tofile=f"b/{rel_path}",
                lineterm="",
                n=2,
            )
            diff_text = "\n".join(diff_lines)
            mutant_num = start_index + offset

            mutants.append(
                MutantSpec(
                    mutant_id=f"MUT-{mutant_num:03d}",
                    relative_file=rel_path,
                    operator=site.operator,
                    description=site.description,
                    lineno=site.lineno,
                    diff=diff_text,
                    mutated_source=mutated_source,
                )
            )

        return mutants

    def generate_mutants(self, target_paths: list[Path]) -> list[MutantSpec]:
        all_mutants: list[MutantSpec] = []
        for py_file in self.collect_python_files(target_paths):
            batch = self.generate_mutants_for_file(py_file, start_index=len(all_mutants) + 1)
            all_mutants.extend(batch)
        return all_mutants
