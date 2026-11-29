import json
from pathlib import Path
from typing import Any, cast

import httpx

from specmut.openapi.models import (
    EndpointSpec,
    OpenAPISpec,
    ParameterSpec,
    ParamLocation,
    ResponseSpec,
    SchemaField,
)

HTTP_METHODS = {"get", "post", "put", "patch", "delete", "options", "head"}


class OpenAPIParseError(Exception):
    pass


def load_openapi_spec(source: str | Path, timeout: float = 15.0) -> OpenAPISpec:
    source_str = str(source)
    if source_str.startswith(("http://", "https://")):
        try:
            response = httpx.get(source_str, timeout=timeout)
            response.raise_for_status()
            raw_data = response.json()
        except httpx.HTTPError as exc:
            raise OpenAPIParseError(
                f"Failed to fetch OpenAPI spec from {source_str}: {exc}"
            ) from exc
        base_url = source_str.rsplit("/", 1)[0]
    else:
        path = Path(source_str)
        if not path.is_file():
            raise OpenAPIParseError(f"OpenAPI spec file not found: {path}")
        try:
            raw_data = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise OpenAPIParseError(f"Invalid JSON in {path}: {exc}") from exc
        base_url = None

    if not isinstance(raw_data, dict):
        raise OpenAPIParseError("OpenAPI root document must be a JSON object")

    spec = parse_openapi_dict(raw_data)
    if spec.base_url is None and base_url is not None:
        spec.base_url = base_url
    return spec


def _resolve_ref(
    node: Any,
    root: dict[str, Any],
    visited: frozenset[str] = frozenset(),
) -> Any:
    if isinstance(node, list):
        return [_resolve_ref(item, root, visited) for item in node]

    if not isinstance(node, dict):
        return node

    ref = node.get("$ref")
    if isinstance(ref, str):
        if ref in visited:
            return {"type": "object", "description": f"Circular ref: {ref}"}
        if not ref.startswith("#/"):
            raise OpenAPIParseError(f"External $ref is not supported: {ref}")

        target: Any = root
        for part in ref[2:].split("/"):
            unescaped = part.replace("~1", "/").replace("~0", "~")
            if not isinstance(target, dict) or unescaped not in target:
                raise OpenAPIParseError(f"Unresolved $ref pointer: {ref}")
            target = target[unescaped]

        resolved_target = _resolve_ref(target, root, visited | {ref})
        if isinstance(resolved_target, dict):
            siblings = {k: _resolve_ref(v, root, visited) for k, v in node.items() if k != "$ref"}
            return {**resolved_target, **siblings}
        return resolved_target

    return {k: _resolve_ref(v, root, visited) for k, v in node.items()}


def _normalize_nullable_schema(schema: dict[str, Any]) -> tuple[dict[str, Any], bool]:
    nullable = bool(schema.get("nullable", False))
    any_of = schema.get("anyOf")
    if isinstance(any_of, list):
        non_null_variants = [
            item for item in any_of if isinstance(item, dict) and item.get("type") != "null"
        ]
        has_null = len(non_null_variants) < len(any_of)
        if has_null and len(non_null_variants) == 1:
            merged = {k: v for k, v in schema.items() if k != "anyOf"}
            merged.update(non_null_variants[0])
            return merged, True
    return schema, nullable


def _parse_schema_field(
    name: str,
    raw_schema: dict[str, Any],
    required: bool = False,
) -> SchemaField:
    schema, nullable = _normalize_nullable_schema(raw_schema)
    field_type = str(schema.get("type", "any"))

    nested_fields: list[SchemaField] = []
    if field_type == "object" or isinstance(schema.get("properties"), dict):
        field_type = "object"
        props = schema.get("properties")
        req_list = schema.get("required")
        required_names = set(req_list) if isinstance(req_list, list) else set()
        if isinstance(props, dict):
            for prop_name, prop_schema in props.items():
                if isinstance(prop_schema, dict):
                    nested_fields.append(
                        _parse_schema_field(
                            name=str(prop_name),
                            raw_schema=prop_schema,
                            required=str(prop_name) in required_names,
                        )
                    )

    item_type: str | None = None
    if field_type == "array" and isinstance(schema.get("items"), dict):
        items_dict = schema["items"]
        item_type = str(items_dict.get("type", "any"))

    excl_min = schema.get("exclusiveMinimum")
    excl_max = schema.get("exclusiveMaximum")

    return SchemaField(
        name=name,
        field_type=field_type,
        required=required,
        nullable=nullable,
        description=schema.get("description"),
        default=schema.get("default"),
        enum=schema.get("enum") if isinstance(schema.get("enum"), list) else None,
        minimum=float(schema["minimum"])
        if isinstance(schema.get("minimum"), int | float)
        else None,
        exclusive_minimum=float(excl_min) if isinstance(excl_min, int | float) else None,
        maximum=float(schema["maximum"])
        if isinstance(schema.get("maximum"), int | float)
        else None,
        exclusive_maximum=float(excl_max) if isinstance(excl_max, int | float) else None,
        min_length=int(schema["minLength"]) if isinstance(schema.get("minLength"), int) else None,
        max_length=int(schema["maxLength"]) if isinstance(schema.get("maxLength"), int) else None,
        pattern=str(schema["pattern"]) if isinstance(schema.get("pattern"), str) else None,
        format=str(schema["format"]) if isinstance(schema.get("format"), str) else None,
        nested_fields=nested_fields,
        item_type=item_type,
    )


def _extract_json_schema_fields(content_block: Any) -> list[SchemaField]:
    if not isinstance(content_block, dict):
        return []
    app_json = content_block.get("application/json")
    if not isinstance(app_json, dict):
        return []
    schema = app_json.get("schema")
    if not isinstance(schema, dict):
        return []

    root_field = _parse_schema_field(name="body", raw_schema=schema, required=True)
    if root_field.nested_fields:
        return root_field.nested_fields
    return [root_field]


def parse_openapi_dict(raw_spec: dict[str, Any]) -> OpenAPISpec:
    resolved = _resolve_ref(raw_spec, raw_spec)
    if not isinstance(resolved, dict):
        raise OpenAPIParseError("Resolved OpenAPI document is invalid")

    raw_info = resolved.get("info")
    info: dict[str, Any] = raw_info if isinstance(raw_info, dict) else {}
    title = str(info.get("title", "Untitled API"))
    version = str(info.get("version", "0.0.0"))

    base_url: str | None = None
    servers = resolved.get("servers")
    if isinstance(servers, list) and servers and isinstance(servers[0], dict):
        url_val = servers[0].get("url")
        if isinstance(url_val, str) and url_val.startswith(("http://", "https://")):
            base_url = url_val.rstrip("/")

    paths = resolved.get("paths")
    if not isinstance(paths, dict):
        raise OpenAPIParseError("OpenAPI document has no valid 'paths' object")

    endpoints: list[EndpointSpec] = []
    for path_str, path_item in paths.items():
        if not isinstance(path_item, dict):
            continue

        raw_shared = path_item.get("parameters")
        shared_params: list[Any] = raw_shared if isinstance(raw_shared, list) else []

        for method, operation in path_item.items():
            method_lower = str(method).lower()
            if method_lower not in HTTP_METHODS or not isinstance(operation, dict):
                continue

            raw_op = operation.get("parameters")
            op_params: list[Any] = raw_op if isinstance(raw_op, list) else []
            parsed_params: list[ParameterSpec] = []
            for raw_param in [*shared_params, *op_params]:
                if not isinstance(raw_param, dict):
                    continue
                loc = str(raw_param.get("in", "query"))
                if loc not in {"path", "query", "header", "cookie"}:
                    continue
                param_name = str(raw_param.get("name", ""))
                param_req = bool(raw_param.get("required", False))
                raw_param_schema = raw_param.get("schema")
                param_schema: dict[str, Any] = (
                    raw_param_schema if isinstance(raw_param_schema, dict) else {"type": "string"}
                )
                parsed_params.append(
                    ParameterSpec(
                        name=param_name,
                        location=cast(ParamLocation, loc),
                        required=param_req,
                        schema_info=_parse_schema_field(param_name, param_schema, param_req),
                    )
                )

            req_body = operation.get("requestBody")
            req_required = False
            req_fields: list[SchemaField] = []
            if isinstance(req_body, dict):
                req_required = bool(req_body.get("required", False))
                req_fields = _extract_json_schema_fields(req_body.get("content"))

            raw_responses = operation.get("responses")
            parsed_responses: list[ResponseSpec] = []
            if isinstance(raw_responses, dict):
                for status_str, resp_obj in raw_responses.items():
                    if not str(status_str).isdigit() or not isinstance(resp_obj, dict):
                        continue
                    parsed_responses.append(
                        ResponseSpec(
                            status_code=int(status_str),
                            description=str(resp_obj.get("description", "")),
                            fields=_extract_json_schema_fields(resp_obj.get("content")),
                        )
                    )

            tags_raw = operation.get("tags")
            tags = [str(t) for t in tags_raw] if isinstance(tags_raw, list) else []

            endpoints.append(
                EndpointSpec(
                    method=method_lower.upper(),
                    path=str(path_str),
                    operation_id=(
                        str(operation["operationId"])
                        if isinstance(operation.get("operationId"), str)
                        else None
                    ),
                    summary=(
                        str(operation["summary"])
                        if isinstance(operation.get("summary"), str)
                        else None
                    ),
                    tags=tags,
                    parameters=parsed_params,
                    request_body_required=req_required,
                    request_fields=req_fields,
                    responses=sorted(parsed_responses, key=lambda r: r.status_code),
                )
            )

    return OpenAPISpec(
        title=title,
        version=version,
        base_url=base_url,
        endpoints=endpoints,
    )


def chunk_openapi_spec(spec: OpenAPISpec, max_endpoints_per_chunk: int = 8) -> list[OpenAPISpec]:
    """Splits large OpenAPI specs into domain-grouped chunks to prevent LLM context overflow."""
    if len(spec.endpoints) <= max_endpoints_per_chunk:
        return [spec]

    buckets: dict[str, list[EndpointSpec]] = {}
    for ep in spec.endpoints:
        group_key = ep.tags[0] if ep.tags else (ep.path.strip("/").split("/", 1)[0] or "default")
        buckets.setdefault(group_key, []).append(ep)

    chunks: list[OpenAPISpec] = []
    current_batch: list[EndpointSpec] = []

    for group_endpoints in buckets.values():
        for i in range(0, len(group_endpoints), max_endpoints_per_chunk):
            piece = group_endpoints[i : i + max_endpoints_per_chunk]
            if len(current_batch) + len(piece) > max_endpoints_per_chunk and current_batch:
                chunks.append(spec.model_copy(update={"endpoints": current_batch}))
                current_batch = []
            current_batch.extend(piece)

    if current_batch:
        chunks.append(spec.model_copy(update={"endpoints": current_batch}))

    return chunks
