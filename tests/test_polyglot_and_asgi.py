from pathlib import Path

from specmut.mutator.engine import MutationEngine
from specmut.openapi.parser import chunk_openapi_spec, load_openapi_spec

FIXTURE_PATH = Path(__file__).parent / "fixtures" / "sample_openapi.json"


def test_engine_mutates_typescript_and_cpp_files(tmp_path: Path) -> None:
    ts_file = tmp_path / "walletController.ts"
    ts_file.write_text(
        "export function transfer(amount: number, active: boolean): boolean {\n"
        "  if (!active || amount <= 0) {\n"
        "    return false;\n"
        "  }\n"
        "  const fee = amount + 10;\n"
        "  if (fee === 10) return false;\n"
        "  return true;\n"
        "}\n",
        encoding="utf-8",
    )

    cpp_file = tmp_path / "handler.cpp"
    cpp_file.write_text(
        "int check_limit(int balance, int amount) {\n"
        "  if (balance >= amount && amount > 0) {\n"
        "    return 201;\n"
        "  }\n"
        "  return 400;\n"
        "}\n",
        encoding="utf-8",
    )

    engine = MutationEngine(project_root=tmp_path)
    mutants = engine.generate_mutants([ts_file, cpp_file])
    operators = {m.operator for m in mutants}
    files = {m.relative_file for m in mutants}

    assert "walletController.ts" in files
    assert "handler.cpp" in files
    assert "boundary_cmp" in operators
    assert "bool_logic" in operators
    assert "unary_not" in operators
    assert "arithmetic" in operators
    assert "return_value" in operators
    assert "status_code" in operators


def test_openapi_chunking_splits_large_specs() -> None:
    spec = load_openapi_spec(FIXTURE_PATH)
    large_spec = spec.model_copy(update={"endpoints": spec.endpoints * 3})
    chunks = chunk_openapi_spec(large_spec, max_endpoints_per_chunk=5)

    assert len(chunks) >= 3
    assert all(len(c.endpoints) <= 5 for c in chunks)
    assert sum(len(c.endpoints) for c in chunks) == len(large_spec.endpoints)
