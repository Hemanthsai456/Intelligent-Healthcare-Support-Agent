from fastapi import APIRouter

from app.api.v1.routes import (
    admin,
    appeals,
    auth,
    benefits,
    chat,
    claim_operations,
    claims,
    denial_reviews,
    denials,
    document_reviews,
    documents,
    fhir,
    health,
    knowledge,
    monitoring,
    notifications,
    prior_authorizations,
    requirements,
    support_cases,
)

api_router = APIRouter()
api_router.include_router(admin.router)
api_router.include_router(documents.router)
api_router.include_router(document_reviews.router)
api_router.include_router(denials.router)
api_router.include_router(denial_reviews.router)
api_router.include_router(support_cases.router)
api_router.include_router(requirements.router)
api_router.include_router(chat.router)
api_router.include_router(health.router)
api_router.include_router(auth.router)
api_router.include_router(claims.router)
api_router.include_router(claim_operations.router)
api_router.include_router(prior_authorizations.router)
api_router.include_router(appeals.router)
api_router.include_router(notifications.router)
api_router.include_router(fhir.router)
api_router.include_router(benefits.router)
api_router.include_router(knowledge.router)
api_router.include_router(monitoring.router)
