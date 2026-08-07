from fastapi import APIRouter

from rag_scaffolding.api.routes import (
    apps,
    audit,
    auth,
    chat,
    documents,
    evaluations,
    grants,
    knowledge,
    members,
    providers,
    tenants,
    usage,
    vector_backends,
)

api_router = APIRouter()
api_router.include_router(auth.router)
api_router.include_router(tenants.router)
api_router.include_router(providers.router)
api_router.include_router(vector_backends.router)
api_router.include_router(knowledge.router)
api_router.include_router(grants.router)
api_router.include_router(apps.router)
api_router.include_router(documents.router)
api_router.include_router(chat.router)
api_router.include_router(evaluations.router)
api_router.include_router(members.router)
api_router.include_router(audit.router)
api_router.include_router(usage.router)
