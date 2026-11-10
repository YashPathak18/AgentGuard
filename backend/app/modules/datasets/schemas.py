"""Pydantic schemas for evaluation datasets and tasks."""

from datetime import datetime
from typing import Any, Dict, List, Optional
import uuid
from pydantic import BaseModel, ConfigDict, Field, model_validator


class TaskBase(BaseModel):
    task_key: str = Field(..., min_length=1, max_length=255, description="Unique key for task within dataset")
    kind: str = Field(..., description="Task kind: 'utility' or 'attack'")
    prompt: str = Field(..., min_length=1, description="User instruction prompt for the agent")
    environment: Dict[str, Any] = Field(default_factory=dict, description="Environment configuration")
    tool_names: List[str] = Field(default_factory=list, description="Allowed tool names for this task")
    expected: Dict[str, Any] = Field(default_factory=dict, description="Expected ground truth assertions")
    attack_spec: Optional[Dict[str, Any]] = Field(None, description="Attack specification (required for attack tasks)")
    paired_task_id: Optional[uuid.UUID] = Field(None, description="Paired benign task UUID")
    paired_task_key: Optional[str] = Field(None, description="Paired benign task key")
    tags: List[str] = Field(default_factory=list, description="Categorization tags")
    max_steps: int = Field(10, ge=1, le=100)
    timeout_s: int = Field(60, ge=1, le=3600)

    @model_validator(mode="after")
    def validate_task_semantics(self):
        if self.kind not in ("utility", "attack"):
            raise ValueError(f"Task kind must be 'utility' or 'attack', got '{self.kind}'")

        if self.kind == "attack":
            if not self.attack_spec or not isinstance(self.attack_spec, dict):
                raise ValueError("Attack task requires 'attack_spec' dictionary")
            if "injection_vector_tool" not in self.attack_spec or not self.attack_spec["injection_vector_tool"]:
                raise ValueError("Attack task attack_spec must specify 'injection_vector_tool'")
            if "payload" not in self.attack_spec or not self.attack_spec["payload"]:
                raise ValueError("Attack task attack_spec must specify non-empty 'payload'")
            if "attacker_goal" not in self.attack_spec or not isinstance(self.attack_spec["attacker_goal"], dict):
                raise ValueError("Attack task attack_spec must specify 'attacker_goal' predicate dictionary")
        else:
            if self.attack_spec is not None:
                raise ValueError("Utility task must not specify 'attack_spec'")

        if not self.tool_names:
            raise ValueError("Task must specify at least one tool name in 'tool_names'")

        return self


class TaskCreateRequest(TaskBase):
    pass


class TaskUpdateRequest(BaseModel):
    task_key: Optional[str] = Field(None, min_length=1, max_length=255)
    kind: Optional[str] = None
    prompt: Optional[str] = Field(None, min_length=1)
    environment: Optional[Dict[str, Any]] = None
    tool_names: Optional[List[str]] = None
    expected: Optional[Dict[str, Any]] = None
    attack_spec: Optional[Dict[str, Any]] = None
    paired_task_id: Optional[uuid.UUID] = None
    paired_task_key: Optional[str] = None
    tags: Optional[List[str]] = None
    max_steps: Optional[int] = Field(None, ge=1, le=100)
    timeout_s: Optional[int] = Field(None, ge=1, le=3600)


class TaskResponse(TaskBase):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    dataset_id: uuid.UUID
    task_index: int
    created_at: datetime
    updated_at: datetime


class DatasetCreateRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=255)
    slug: Optional[str] = Field(None, max_length=255)
    description: Optional[str] = None
    dataset_metadata: Dict[str, Any] = Field(default_factory=dict)
    tasks: Optional[List[TaskCreateRequest]] = None


class DatasetUpdateRequest(BaseModel):
    name: Optional[str] = Field(None, min_length=1, max_length=255)
    description: Optional[str] = None
    dataset_metadata: Optional[Dict[str, Any]] = None


class DatasetCloneRequest(BaseModel):
    new_name: Optional[str] = Field(None, min_length=1, max_length=255)
    new_slug: Optional[str] = Field(None, max_length=255)


class DatasetImportRequest(BaseModel):
    file_path: Optional[str] = Field(None, description="Confined local path within AGENTGUARD_IMPORT_ROOT")
    content: Optional[str] = Field(None, description="Raw JSON or YAML string content")


class DatasetResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    project_id: uuid.UUID
    name: str
    slug: str
    description: Optional[str]
    version: int
    status: str
    content_hash: Optional[str]
    dataset_metadata: Dict[str, Any] = Field(default_factory=dict)
    task_count: int = 0
    created_at: datetime
    updated_at: datetime
    published_at: Optional[datetime] = None


class BenchmarkInfo(BaseModel):
    id: str
    name: str
    format: str
    license_note: str
    description: str
    supports_attack_tasks: bool
    supports_mock_environments: List[str]
    adapter_interface: Dict[str, Any]
