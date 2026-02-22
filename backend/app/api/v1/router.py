"""
API v1 Router — aggregates all endpoint routers.
Every router is prefixed and tagged for OpenAPI grouping.
"""
from fastapi import APIRouter

from app.api.v1.endpoints import (
    auth,
    users,
    organisations,
    hcps,
    consent,
    rep_portal,
    campaigns,
    content,
    compliance,
    agents,
    deployments,
    analytics,
    billing,
    settings as settings_router,
    webhooks,
)

api_router = APIRouter()

# ── Auth & Users ──────────────────────────────────────────────────────────────
api_router.include_router(auth.router,          prefix="/auth",          tags=["Authentication"])
api_router.include_router(users.router,         prefix="/users",         tags=["Users"])
api_router.include_router(organisations.router, prefix="/organisations",  tags=["Organisations"])

# ── HCP Data ──────────────────────────────────────────────────────────────────
api_router.include_router(hcps.router,          prefix="/hcps",          tags=["HCPs"])
api_router.include_router(consent.router,       prefix="/consent",       tags=["Consent Engine"])
api_router.include_router(rep_portal.router,    prefix="/rep-portal",    tags=["Rep Portal"])

# ── Campaigns ─────────────────────────────────────────────────────────────────
api_router.include_router(campaigns.router,     prefix="/campaigns",     tags=["Campaigns"])
api_router.include_router(content.router,       prefix="/content",       tags=["Content Assets"])
api_router.include_router(compliance.router,    prefix="/compliance",    tags=["Compliance"])

# ── Agent Orchestration ───────────────────────────────────────────────────────
api_router.include_router(agents.router,        prefix="/agents",        tags=["Agent Orchestration"])
api_router.include_router(deployments.router,   prefix="/deployments",   tags=["Deployments"])

# ── Analytics ─────────────────────────────────────────────────────────────────
api_router.include_router(analytics.router,     prefix="/analytics",     tags=["Analytics"])

# ── Platform ──────────────────────────────────────────────────────────────────
api_router.include_router(billing.router,       prefix="/billing",       tags=["Billing & Subscriptions"])
api_router.include_router(settings_router.router, prefix="/settings",    tags=["Settings"])
api_router.include_router(webhooks.router,      prefix="/webhooks",      tags=["Webhooks"])
