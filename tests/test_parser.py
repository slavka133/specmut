from pathlib import Path

import pytest

from specmut.openapi.parser import OpenAPIParseError, load_openapi_spec, parse_openapi_dict

FIXTURE_PATH = Path(__file__).parent / "fixtures" / "sample_openapi.json"


def test_load_demo_openapi_fixture() -> None:
    spec = load_openapi_spec(FIXTURE_PATH)

    assert spec.title == "Demo Wallet & Transfers API"
    assert spec.version == "0.1.0"
    assert len(spec.endpoints) == 6

    paths = {(ep.method, ep.path) for ep in spec.endpoints}
    assert ("POST", "/wallets") in paths
    assert ("POST", "/wallets/{wallet_id}/deposit") in paths
    assert ("POST", "/transfers") in paths
    assert ("POST", "/wallets/{wallet_id}/freeze") in paths


def test_deposit_constraints_extracted() -> None:
    spec = load_openapi_spec(FIXTURE_PATH)
    deposit_ep = next(
        ep
        for ep in spec.endpoints
        if ep.method == "POST" and ep.path == "/wallets/{wallet_id}/deposit"
    )

    assert deposit_ep.request_body_required is True
    assert len(deposit_ep.request_fields) == 1

    amount_field = deposit_ep.request_fields[0]
    assert amount_field.name == "amount"
    assert amount_field.exclusive_minimum == 0.0
    assert amount_field.maximum == 50000.0
    assert {r.status_code for r in deposit_ep.responses} == {200, 400, 404, 409, 422}


def test_nullable_header_normalized() -> None:
    spec = load_openapi_spec(FIXTURE_PATH)
    freeze_ep = next(
        ep
        for ep in spec.endpoints
        if ep.method == "POST" and ep.path == "/wallets/{wallet_id}/freeze"
    )
    header_param = next(p for p in freeze_ep.parameters if p.name == "X-Admin-Key")
    assert header_param.location == "header"
    assert header_param.schema_info.field_type == "string"
    assert header_param.schema_info.nullable is True


def test_circular_ref_does_not_crash() -> None:
    circular_spec = {
        "openapi": "3.1.0",
        "info": {"title": "Cycle API", "version": "1.0.0"},
        "paths": {
            "/nodes": {
                "post": {
                    "requestBody": {
                        "required": True,
                        "content": {
                            "application/json": {"schema": {"$ref": "#/components/schemas/Node"}}
                        },
                    },
                    "responses": {"200": {"description": "OK"}},
                }
            }
        },
        "components": {
            "schemas": {
                "Node": {
                    "type": "object",
                    "properties": {
                        "name": {"type": "string"},
                        "parent": {"$ref": "#/components/schemas/Node"},
                    },
                }
            }
        },
    }
    parsed = parse_openapi_dict(circular_spec)
    assert len(parsed.endpoints) == 1
    assert parsed.endpoints[0].request_fields[0].name == "name"


def test_missing_file_raises_parse_error() -> None:
    with pytest.raises(OpenAPIParseError):
        load_openapi_spec("non_existent_openapi.json")
