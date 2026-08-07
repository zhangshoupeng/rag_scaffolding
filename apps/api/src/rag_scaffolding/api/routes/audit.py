from fastapi import APIRouter, Query
from sqlalchemy import select

from rag_scaffolding.api.dependencies import AdminDep, SessionDep
from rag_scaffolding.models.entities import AuditEvent, User
from rag_scaffolding.schemas.api import AuditEventResponse

router = APIRouter(prefix="/audit-events", tags=["audit"])


@router.get("", response_model=list[AuditEventResponse])
async def list_audit_events(
    session: SessionDep,
    principal: AdminDep,
    limit: int = Query(default=100, ge=1, le=500),
) -> list[AuditEventResponse]:
    rows = (
        await session.execute(
            select(AuditEvent, User)
            .outerjoin(User, User.id == AuditEvent.actor_user_id)
            .where(AuditEvent.tenant_id == principal.tenant_id)
            .order_by(AuditEvent.created_at.desc())
            .limit(limit)
        )
    ).all()
    return [
        AuditEventResponse(
            id=event.id,
            actor_user_id=event.actor_user_id,
            actor_email=user.email if user else None,
            actor_display_name=user.display_name if user else None,
            action=event.action,
            resource_type=event.resource_type,
            resource_id=event.resource_id,
            details=event.details,
            ip_address=event.ip_address,
            created_at=event.created_at,
        )
        for event, user in rows
    ]
