from fastapi import APIRouter

from rag_scaffolding.api.dependencies import PrincipalDep, SessionDep, SettingsDep
from rag_scaffolding.schemas.api import QuotaLimits, QuotaValues, TenantUsageResponse
from rag_scaffolding.services.quotas import quota_limits, tenant_usage

router = APIRouter(prefix="/usage", tags=["usage"])


@router.get("", response_model=TenantUsageResponse)
async def get_tenant_usage(
    session: SessionDep,
    settings: SettingsDep,
    principal: PrincipalDep,
) -> TenantUsageResponse:
    usage = await tenant_usage(session, principal.tenant_id)
    limits = quota_limits(settings)
    return TenantUsageResponse(
        usage=QuotaValues(**usage),
        limits=QuotaLimits(**limits),
    )
