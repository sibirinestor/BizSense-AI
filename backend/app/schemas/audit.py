from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class AuditLogRead(BaseModel):
    id: str
    business_id: str | None = None
    actor_user_id: str | None = None
    actor_role: str
    action: str
    resource_type: str
    resource_id: str | None = None
    status: str
    ip_address: str | None = None
    user_agent: str | None = None
    metadata: dict = Field(default_factory=dict)
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)
