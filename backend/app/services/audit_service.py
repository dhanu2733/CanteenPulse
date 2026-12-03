"""Audit trail for administrative and authentication events."""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.utils import dumps, iso
from app.models import AuditLog, User


def log(
    db: Session,
    *,
    action: str,
    user: User | None = None,
    entity: str | None = None,
    entity_id: str | int | None = None,
    details: Any | None = None,
    ip_address: str | None = None,
    commit: bool = True,
) -> AuditLog:
    """Append one audit row. Never raises for missing users (NULL user_id)."""
    entry = AuditLog(
        user_id=user.id if user is not None else None,
        user_email=user.email if user is not None else None,
        action=action,
        entity=entity,
        entity_id=str(entity_id) if entity_id is not None else None,
        details=dumps(details) if details is not None else None,
        ip_address=ip_address,
    )
    db.add(entry)
    if commit:
        db.commit()
        db.refresh(entry)
    return entry


def recent(db: Session, limit: int = 100) -> dict:
    stmt = select(AuditLog).order_by(AuditLog.created_at.desc()).limit(limit)
    rows = list(db.scalars(stmt))
    total = db.query(AuditLog).count()
    return {
        "items": [
            {
                "id": row.id,
                "user_email": row.user_email,
                "action": row.action,
                "entity": row.entity,
                "entity_id": row.entity_id,
                "details": row.details,
                "ip_address": row.ip_address,
                "created_at": iso(row.created_at),
            }
            for row in rows
        ],
        "total": total,
    }
