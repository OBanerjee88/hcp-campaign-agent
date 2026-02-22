"""
Campaign Endpoints — create, manage, and monitor campaigns.
Campaign creation triggers the agent orchestration pipeline.
"""
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, HTTPException, Query, status

from app.api.dependencies.auth import AuthUser, CampaignManagerUser, DB, Pagination
from app.schemas.campaign import (
    CampaignBriefCreate,
    CampaignConsentGateResponse,
    CampaignListResponse,
    CampaignResponse,
    CampaignStatusResponse,
)
from app.services.campaign_service import CampaignService
from app.workers.tasks import run_campaign_pipeline

router = APIRouter()


@router.get("", response_model=CampaignListResponse)
async def list_campaigns(
    current: AuthUser,
    db: DB,
    pagination: Pagination,
    status_filter: str | None = Query(None, alias="status"),
    brand_id: UUID | None = None,
):
    """List all campaigns for the organisation."""
    service = CampaignService(db)
    campaigns, total = await service.list_campaigns(
        org_id=current.org_id,
        status=status_filter,
        brand_id=str(brand_id) if brand_id else None,
        limit=pagination.limit,
        offset=pagination.offset,
    )
    return CampaignListResponse(items=campaigns, total=total, page=pagination.page, page_size=pagination.page_size)


@router.post("", response_model=CampaignResponse, status_code=status.HTTP_201_CREATED)
async def create_campaign(
    payload: CampaignBriefCreate,
    background_tasks: BackgroundTasks,
    current: CampaignManagerUser,
    db: DB,
):
    """
    Create a new campaign from a natural language brief.
    The agent pipeline starts automatically — research agent begins immediately.
    """
    service = CampaignService(db)
    campaign = await service.create_campaign(
        org_id=current.org_id,
        created_by=current.user_id,
        payload=payload,
    )
    # Kick off the agent pipeline asynchronously
    background_tasks.add_task(
        run_campaign_pipeline,
        campaign_id=str(campaign.id),
        org_id=current.org_id,
    )
    return campaign


@router.get("/{campaign_id}", response_model=CampaignResponse)
async def get_campaign(campaign_id: UUID, current: AuthUser, db: DB):
    """Get full campaign details including current agent state."""
    service = CampaignService(db)
    campaign = await service.get_campaign(str(campaign_id), org_id=current.org_id)
    if not campaign:
        raise HTTPException(status_code=404, detail="Campaign not found")
    return campaign


@router.get("/{campaign_id}/status", response_model=CampaignStatusResponse)
async def get_campaign_status(campaign_id: UUID, current: AuthUser, db: DB):
    """
    Real-time campaign status — which agent is running, what's been completed.
    Poll this endpoint every 5 seconds from the frontend status board.
    """
    service = CampaignService(db)
    return await service.get_campaign_status(str(campaign_id), org_id=current.org_id)


@router.get("/{campaign_id}/consent-gate", response_model=CampaignConsentGateResponse)
async def get_consent_gate(campaign_id: UUID, current: AuthUser, db: DB):
    """
    Pre-deployment consent summary. Shows exactly how many HCPs will be
    contacted per channel and how many are excluded — and why.
    Must be reviewed before deploying.
    """
    service = CampaignService(db)
    return await service.get_consent_gate(str(campaign_id), org_id=current.org_id)


@router.post("/{campaign_id}/pause")
async def pause_campaign(campaign_id: UUID, current: CampaignManagerUser, db: DB):
    """Pause an in-progress campaign. Can be resumed from the last agent checkpoint."""
    service = CampaignService(db)
    return await service.pause_campaign(str(campaign_id), org_id=current.org_id, paused_by=current.user_id)


@router.post("/{campaign_id}/resume", status_code=status.HTTP_202_ACCEPTED)
async def resume_campaign(campaign_id: UUID, background_tasks: BackgroundTasks, current: CampaignManagerUser, db: DB):
    """Resume a paused campaign from its last agent checkpoint."""
    service = CampaignService(db)
    campaign = await service.resume_campaign(str(campaign_id), org_id=current.org_id)
    background_tasks.add_task(run_campaign_pipeline, campaign_id=str(campaign_id), org_id=current.org_id, resume=True)
    return campaign


@router.post("/{campaign_id}/deploy", status_code=status.HTTP_202_ACCEPTED)
async def deploy_campaign(campaign_id: UUID, background_tasks: BackgroundTasks, current: CampaignManagerUser, db: DB):
    """
    Trigger deployment after consent gate and compliance gate are both passed.
    This enqueues the Deploy Agent — actual sends happen asynchronously.
    """
    service = CampaignService(db)
    campaign = await service.get_campaign(str(campaign_id), org_id=current.org_id)
    if not campaign:
        raise HTTPException(status_code=404, detail="Campaign not found")
    if campaign.status not in ("compliance_passed", "ready_to_deploy"):
        raise HTTPException(
            status_code=400,
            detail=f"Campaign cannot be deployed in status '{campaign.status}'. Must be 'compliance_passed'."
        )
    background_tasks.add_task(
        run_campaign_pipeline,
        campaign_id=str(campaign_id),
        org_id=current.org_id,
        start_node="deploy_agent",
    )
    return {"message": "Deployment queued", "campaign_id": str(campaign_id)}
