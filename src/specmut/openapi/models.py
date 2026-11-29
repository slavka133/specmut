from typing import Any, Literal

from pydantic import BaseModel, Field

ParamLocation = Literal["path", "query", "header", "cookie"]


class SchemaField(BaseModel):
    name: str
    field_type: str = "any"
    required: bool = False
    nullable: bool = False
    description: str | None = None
    default: Any = None
    enum: list[Any] | None = None
    minimum: float | None = None
    exclusive_minimum: float | None = None
    maximum: float | None = None
    exclusive_maximum: float | None = None
    min_length: int | None = None
    max_length: int | None = None
    pattern: str | None = None
    format: str | None = None
    nested_fields: list["SchemaField"] = Field(default_factory=list)
    item_type: str | None = None

    def constraints_summary(self) -> str:
        parts: list[str] = [self.field_type]
        if self.nullable:
            parts.append("nullable")
        if self.required:
            parts.append("required")
        if self.enum is not None:
            parts.append(f"enum={self.enum}")
        if self.minimum is not None:
            parts.append(f">={self.minimum}")
        if self.exclusive_minimum is not None:
            parts.append(f">{self.exclusive_minimum}")
        if self.maximum is not None:
            parts.append(f"<={self.maximum}")
        if self.exclusive_maximum is not None:
            parts.append(f"<{self.exclusive_maximum}")
        if self.min_length is not None:
            parts.append(f"min_len={self.min_length}")
        if self.max_length is not None:
            parts.append(f"max_len={self.max_length}")
        if self.pattern is not None:
            parts.append(f"pattern={self.pattern!r}")
        if self.format is not None:
            parts.append(f"format={self.format}")
        return ", ".join(parts)


class ParameterSpec(BaseModel):
    name: str
    location: ParamLocation
    required: bool = False
    schema_info: SchemaField


class ResponseSpec(BaseModel):
    status_code: int
    description: str = ""
    fields: list[SchemaField] = Field(default_factory=list)


class EndpointSpec(BaseModel):
    method: str
    path: str
    operation_id: str | None = None
    summary: str | None = None
    tags: list[str] = Field(default_factory=list)
    parameters: list[ParameterSpec] = Field(default_factory=list)
    request_body_required: bool = False
    request_fields: list[SchemaField] = Field(default_factory=list)
    responses: list[ResponseSpec] = Field(default_factory=list)

    def to_prompt_block(self) -> str:
        lines: list[str] = [f"### {self.method.upper()} {self.path}"]
        if self.summary:
            lines.append(f"Summary: {self.summary}")

        if self.parameters:
            lines.append("Parameters:")
            for param in self.parameters:
                lines.append(
                    f"  - [{param.location}] {param.name}: "
                    f"{param.schema_info.constraints_summary()}"
                )

        if self.request_fields:
            req_flag = "required" if self.request_body_required else "optional"
            lines.append(f"JSON Request Body ({req_flag}):")
            for field in self.request_fields:
                lines.append(f"  - {field.name}: {field.constraints_summary()}")

        if self.responses:
            lines.append("Documented Responses:")
            for resp in self.responses:
                resp_fields = f" -> fields: {[f.name for f in resp.fields]}" if resp.fields else ""
                lines.append(f"  - HTTP {resp.status_code}: {resp.description}{resp_fields}")

        return "\n".join(lines)


class OpenAPISpec(BaseModel):
    title: str = "Untitled API"
    version: str = "0.0.0"
    base_url: str | None = None
    endpoints: list[EndpointSpec] = Field(default_factory=list)

    def to_prompt_context(self) -> str:
        header = f"API: {self.title} (v{self.version})\n"
        blocks = [ep.to_prompt_block() for ep in self.endpoints]
        return header + "\n\n".join(blocks)
