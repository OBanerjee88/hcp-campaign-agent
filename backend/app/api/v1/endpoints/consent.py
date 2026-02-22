"""
Consent Engine Endpoints — opt-out processing, suppression, LIA, preference centre.
These are the most legally critical endpoints in the system.
"""
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, Request, status

from app.api.dependencies.auth import AdminUser, AuthUser, DB, MedicalReviewerUser
from app.schemas.consent import (
    CampaignConsentGateResponse,
    HCPConsentFullRecord,
    LIAGenerateRequest,
    LIAResponse,
    OptOutRequest,
    OptOutResponse,
    PreferenceCentreUpdate,
    PreferenceCentreUpdateResponse,
    PreferenceCentreView,
    SuppressionAddRequest,
    SuppressionCheckResponse,
)
from app.services.consent_service import ConsentService

router = APIRouter()


# ── HCP Consent Record ────────────────────────────────────────────────────────

@router.get("/hcps/{hcp_id}", response_model=HCPConsentFullRecord)
async def get_hcp_consent(hcp_id: UUID, current: AuthUser, db: DB):
    """Full consent record for an HCP — includes audit trail of all events."""
    service = ConsentService(db)
    record = await service.get_full_record(str(hcp_id), org_id=current.org_id)
    if not record:
        raise HTTPException(status_code=404, detail="Consent record not found")
    return record


# ── Opt-Out ───────────────────────────────────────────────────────────────────

@router.post("/opt-out", response_model=OptOutResponse)
async def process_optout(payload: OptOutRequest, request: Request, db: DB):
    """
    Process an HCP opt-out. No authentication required — this endpoint must
    be accessible from preference centre links and unsubscribe links in emails.
    
    Atomically: updates consent record → logs event → adds to suppression list (if global).
    Completes in < 100ms — any in-flight sends are blocked within 30s.
    """
    service = ConsentService(db)
    return await service.process_optout(
        hcp_id=str(payload.hcp_id),
        channel=payload.channel,
        source=payload.source,
        reason=payload.reason,
        ip_address=request.client.host if request.client else None,
    )


@router.get("/check/{hcp_id}")
async def check_contactable(
    hcp_id: UUID,
    current: AuthUser,
    db: DB,
    channel: str = Query(..., description="Channel to check: email | rep_visit | digital_ads | clm"),
):
    """
    Check if an HCP is contactable on a given channel.
    Calls the is_hcp_contactable() DB function directly.
    """
    service = ConsentService(db)
    contactable = await service.is_contactable(
        str(hcp_id), org_id=current.org_id, channel=channel
    )
    return {"hcp_id": str(hcp_id), "channel": channel, "is_contactable": contactable}


# ── GDPR Data Subject Access Request ─────────────────────────────────────────

@router.get("/dsar/{hcp_id}")
async def get_dsar_export(hcp_id: UUID, current: MedicalReviewerUser, db: DB):
    """
    Data Subject Access Request — returns complete consent history and all
    personal data held for an HCP. Required by GDPR Article 15.
    """
    service = ConsentService(db)
    return await service.generate_dsar_export(str(hcp_id), org_id=current.org_id)


# ── Suppression List ──────────────────────────────────────────────────────────

@router.post("/suppress", status_code=status.HTTP_201_CREATED)
async def add_to_suppression(payload: SuppressionAddRequest, current: MedicalReviewerUser, db: DB):
    """Add an HCP, email, or NPI to the master suppression list."""
    service = ConsentService(db)
    return await service.add_to_suppression_list(
        org_id=current.org_id,
        payload=payload,
        suppressed_by=current.user_id,
    )


@router.get("/suppress/check", response_model=SuppressionCheckResponse)
async def check_suppression(
    current: AuthUser,
    db: DB,
    email: str | None = None,
    npi_number: str | None = None,
    hcp_id: UUID | None = None,
):
    """Check if an email, NPI, or HCP ID is on the suppression list."""
    if not any([email, npi_number, hcp_id]):
        raise HTTPException(status_code=400, detail="Provide at least one of: email, npi_number, hcp_id")
    service = ConsentService(db)
    return await service.check_suppression(
        org_id=current.org_id,
        email=email,
        npi_number=npi_number,
        hcp_id=str(hcp_id) if hcp_id else None,
    )


# ── Legitimate Interest Assessment ────────────────────────────────────────────

@router.post("/lia/generate", response_model=LIAResponse, status_code=status.HTTP_201_CREATED)
async def generate_lia(payload: LIAGenerateRequest, current: MedicalReviewerUser, db: DB):
    """
    Generate a Legitimate Interest Assessment for a campaign or brand.
    The Compliance Agent auto-generates the three-part LIA document.
    A human reviewer must approve it before it becomes valid.
    """
    service = ConsentService(db)
    return await service.generate_lia(org_id=current.org_id, payload=payload, created_by=current.user_id)


@router.post("/lia/{lia_id}/approve", response_model=LIAResponse)
async def approve_lia(lia_id: UUID, current: MedicalReviewerUser, db: DB):
    """Compliance team approves an LIA — makes it valid for use in campaigns."""
    service = ConsentService(db)
    return await service.approve_lia(str(lia_id), approved_by=current.user_id)


@router.get("/lia/{lia_id}", response_model=LIAResponse)
async def get_lia(lia_id: UUID, current: AuthUser, db: DB):
    service = ConsentService(db)
    lia = await service.get_lia(str(lia_id))
    if not lia:
        raise HTTPException(status_code=404, detail="LIA not found")
    return lia


# ── Preference Centre (HCP Self-Service) ──────────────────────────────────────

@router.get("/preference-centre/{token}", response_model=PreferenceCentreView)
async def get_preference_centre(token: str, db: DB):
    """
    Load the preference centre for an HCP using their secure token.
    No login required — token is included in every outbound email.
    """
    service = ConsentService(db)
    view = await service.get_preference_centre(token)
    if not view:
        raise HTTPException(
            status_code=404,
            detail="This link is invalid or has expired. Please contact us to update your preferences."
        )
    return view


@router.post("/preference-centre/{token}", response_model=PreferenceCentreUpdateResponse)
async def update_preference_centre(token: str, payload: PreferenceCentreUpdate, request: Request, db: DB):
    """
    HCP submits updated preferences from the preference centre.
    Instantly updates their consent record and logs the event.
    """
    service = ConsentService(db)
    result = await service.update_preference_centre(
        token=token,
        payload=payload,
        ip_address=request.client.host if request.client else None,
        user_agent=request.headers.get("user-agent"),
    )
    if not result:
        raise HTTPException(status_code=400, detail="Invalid or expired preference centre token")
    return result
