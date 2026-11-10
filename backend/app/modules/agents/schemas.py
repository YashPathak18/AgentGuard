from datetime import datetime
from typing import Any, Dict, List, Optional
import uuid
from pydantic import BaseModel, ConfigDict, Field, model_validator


# ---------------- Model Provider Schemas ----------------


class ModelProviderCreateRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=255)
    provider_type: str = Field(..., pattern="^(mock|openai_compat|openai_compatible)$")
    base_url: Optional[str] = None
    api_key_env_var: Optional[str] = Field(None, max_length=128)
    price_table: Dict[str, Any] = Field(default_factory=dict)


class ModelProviderUpdateRequest(BaseModel):
    name: Optional[str] = Field(None, min_length=1, max_length=255)
    base_url: Optional[str] = None
    api_key_env_var: Optional[str] = None
    price_table: Optional[Dict[str, Any]] = None
    is_active: Optional[bool] = None


class ModelProviderResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    project_id: Optional[uuid.UUID] = None
    name: str
    provider_type: str
    base_url: Optional[str] = None
    api_key_env_var: Optional[str] = None
    price_table: Dict[str, Any]
    is_active: bool
    created_at: datetime
    updated_at: datetime


# ---------------- Agent Schemas ----------------


class AgentCreateRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=255)
    slug: Optional[str] = Field(None, min_length=1, max_length=255)
    description: Optional[str] = None
    adapter_type: str = Field(..., pattern="^(mock|openai_compat|python_callable)$")


class AgentUpdateRequest(BaseModel):
    name: Optional[str] = Field(None, min_length=1, max_length=255)
    description: Optional[str] = None
    is_active: Optional[bool] = None


class AgentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    project_id: uuid.UUID
    name: str
    slug: str
    description: Optional[str] = None
    adapter_type: str
    is_active: bool
    created_at: datetime
    updated_at: datetime


# ---------------- Agent Version Schemas ----------------


class AgentVersionCreateRequest(BaseModel):
    config: Dict[str, Any] = Field(..., description="Full agent version configuration payload")
    model_provider_id: Optional[uuid.UUID] = None


class AgentVersionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    agent_id: uuid.UUID
    version_number: int
    version: Optional[int] = None
    config: Dict[str, Any]
    config_hash: str
    model_provider_id: Optional[uuid.UUID] = None
    created_by_user_id: uuid.UUID
    created_at: datetime

    @model_validator(mode="after")
    def populate_version_alias(self) -> "AgentVersionResponse":
        if self.version is None:
            self.version = self.version_number
        return self


class AgentVersionValidateRequest(BaseModel):
    config: Dict[str, Any]
    adapter_type: Optional[str] = None


class AgentVersionValidateResponse(BaseModel):
    valid: bool
    config_hash: str
    errors: List[str] = Field(default_factory=list)
