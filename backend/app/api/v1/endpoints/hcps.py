"""
HCP Endpoints — search, profile management, NPI lookup, import.
"""
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, File, HTTPException, Query, UploadFile, status

from app.api.dependencies.auth import AuthUser, CampaignManagerUser, DB, Pagination
from app.db.repositories.hcp_repository import HCPRepository
from app.schemas.hcp import (
    HCPCreate,
    HCPListResponse,
    HCPResponse,
    HCPUpdate,
    NPILookupResponse,
    HCPImportResponse,
    HCPSearchParams,
)
from app.services.hcp_service import HCPService
from app.services.npi_service import NPIService

router = APIRouter()


@router.get("", response_model=HCPListResponse)
async def list_hcps(
    current: AuthUser,
    db: DB,
    pagination: Pagination,
    search: str | None = Query(None, description="Full-text search on name, NPI, specialty"),
    specialty: str | None = None,
    state: str | None = None,
    country: str = Query("US", description="Filter by country"),
    consent_status: str | None = Query(None, description="Filter by consent status"),
    has_email: bool | None = None,
):
    """List HCPs for the current organisation with filtering and pagination."""
    repo = HCPRepository(db)
    hcps, total = await repo.list_hcps(
        org_id=current.org_id,
        search=search,
        specialty=specialty,
        state=state,
        country=country,
        consent_status=consent_status,
        has_email=has_email,
        limit=pagination.limit,
        offset=pagination.offset,
    )
    return HCPListResponse(
        items=hcps,
        total=total,
        page=pagination.page,
        page_size=pagination.page_size,
    )


@router.get("/{hcp_id}", response_model=HCPResponse)
async def get_hcp(hcp_id: UUID, current: AuthUser, db: DB):
    """Get full HCP profile including consent status and engagement history."""
    repo = HCPRepository(db)
    hcp = await repo.get_by_id(str(hcp_id), org_id=current.org_id)
    if not hcp:
        raise HTTPException(status_code=404, detail="HCP not found")
    return hcp


@router.post("", response_model=HCPResponse, status_code=status.HTTP_201_CREATED)
async def create_hcp(
    payload: HCPCreate,
    current: CampaignManagerUser,
    db: DB,
):
    """Manually create an HCP profile."""
    service = HCPService(db)
    return await service.create_hcp(org_id=current.org_id, payload=payload)


@router.patch("/{hcp_id}", response_model=HCPResponse)
async def update_hcp(hcp_id: UUID, payload: HCPUpdate, current: CampaignManagerUser, db: DB):
    """Update an HCP profile."""
    service = HCPService(db)
    hcp = await service.update_hcp(str(hcp_id), org_id=current.org_id, payload=payload)
    if not hcp:
        raise HTTPException(status_code=404, detail="HCP not found")
    return hcp


@router.get("/npi/{npi_number}", response_model=NPILookupResponse)
async def lookup_npi(npi_number: str, current: AuthUser):
    """
    Look up an HCP by NPI number from the public NPI Registry.
    Returns enriched profile data — can be used to pre-fill forms.
    No auth header required for the external lookup, but the caller must be authenticated.
    """
    npi_service = NPIService()
    result = await npi_service.lookup(npi_number)
    if not result:
        raise HTTPException(status_code=404, detail=f"NPI {npi_number} not found in registry")
    return result


@router.post("/import/csv", response_model=HCPImportResponse, status_code=status.HTTP_202_ACCEPTED)
async def import_hcps_csv(
    file: UploadFile,
    background_tasks: BackgroundTasks,
    current: CampaignManagerUser,
    db: DB,
    default_consent_source: str = Query(
        "npi_public_record",
        description="Default consent source for imported HCPs"
    ),
):
    """
    Import HCPs from a CSV or XLSX file.
    Processing runs in the background — returns a job ID to track progress.
    Required columns: first_name, last_name. Optional: email, npi_number, specialty, state.
    """
    if file.content_type not in (
        "text/csv",
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        "application/vnd.ms-excel",
    ):
        raise HTTPException(status_code=400, detail="File must be CSV or XLSX")

    content = await file.read()
    if len(content) > 10 * 1024 * 1024:  # 10MB limit
        raise HTTPException(status_code=400, detail="File too large — maximum 10MB")

    service = HCPService(db)
    job = await service.start_import_job(
        org_id=current.org_id,
        file_content=content,
        filename=file.filename or "import.csv",
        default_consent_source=default_consent_source,
        imported_by=current.user_id,
    )

    background_tasks.add_task(service.process_import_job, job.id)
    return HCPImportResponse(job_id=job.id, status="queued", filename=file.filename)


@router.get("/import/{job_id}/status")
async def get_import_status(job_id: UUID, current: AuthUser, db: DB):
    """Check the status of an in-progress HCP import job."""
    service = HCPService(db)
    status = await service.get_import_status(str(job_id), org_id=current.org_id)
    if not status:
        raise HTTPException(status_code=404, detail="Import job not found")
    return status
