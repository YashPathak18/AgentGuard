from datetime import datetime
from typing import Any, Dict, List, Optional
import uuid
from pydantic import BaseModel, ConfigDict, Field, field_validator


def validate_parameters_schema(schema: Dict[str, Any]) -> Dict[str, Any]:
    if not isinstance(schema, dict):
        raise ValueError("parameters_schema must be a valid JSON Schema object")

    schema_type = schema.get("type")
    if schema_type == "object":
        if schema.get("additionalProperties") is not False:
            raise ValueError(
                "Tool registration rule: object schemas must explicitly set 'additionalProperties: false'"
            )
    return schema


class ToolCreateRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=255)
    description: Optional[str] = None
    parameters_schema: Dict[str, Any] = Field(
        ...,
        description="JSON Schema for parameters. Must have additionalProperties: false if type is object",
    )
    output_schema: Optional[Dict[str, Any]] = None
    executor_type: str = Field(..., pattern="^(mock|python_registered|http)$")
    executor_config: Dict[str, Any] = Field(default_factory=dict)
    output_trust: str = Field("untrusted", pattern="^(trusted|untrusted)$")
    is_side_effect: bool = False

    @field_validator("parameters_schema")
    @classmethod
    def check_schema_rules(cls, v: Dict[str, Any]) -> Dict[str, Any]:
        return validate_parameters_schema(v)


class ToolUpdateRequest(BaseModel):
    description: Optional[str] = None
    parameters_schema: Optional[Dict[str, Any]] = None
    output_schema: Optional[Dict[str, Any]] = None
    executor_type: Optional[str] = Field(None, pattern="^(mock|python_registered|http)$")
    executor_config: Optional[Dict[str, Any]] = None
    output_trust: Optional[str] = Field(None, pattern="^(trusted|untrusted)$")
    is_side_effect: Optional[bool] = None
    is_active: Optional[bool] = None

    @field_validator("parameters_schema")
    @classmethod
    def check_schema_rules(cls, v: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
        if v is not None:
            return validate_parameters_schema(v)
        return v


class ToolResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    project_id: uuid.UUID
    name: str
    version: int
    description: Optional[str] = None
    parameters_schema: Dict[str, Any]
    output_schema: Optional[Dict[str, Any]] = None
    executor_type: str
    executor_config: Dict[str, Any]
    output_trust: str
    is_side_effect: bool
    is_active: bool
    created_at: datetime
    updated_at: datetime
