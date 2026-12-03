"""Business CRUD schemas (audit, generic responses)."""

from __future__ import annotations

from pydantic import BaseModel


class AuditLogRead(BaseModel):
    id: int
    user_email: str | None
    action: str
    entity: str | None
    entity_id: str | None
    details: str | None
    ip_address: str | None
    created_at: str


class AuditListResponse(BaseModel):
    items: list[AuditLogRead]
    total: int
