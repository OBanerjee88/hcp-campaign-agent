"""
FastAPI dependencies — auth, RBAC, DB session, pagination.
Used via Depends() in all protected endpoints.
"""
from typing import Annotated
from uuid import UUID

from fastapi import Depends, HTTPException, Query, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jose import JWTError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.security import decode_token
from app.db.models.user import User, UserRole
from app.db.repositories.user_repository import UserRepository

bearer = HTTPBearer(auto_error=True)


class CurrentUser:
    """Resolved current user — attached to every authenticated request."""
    def __init__(self, user: User, org_id: str):
        self.user = user
        self.org_id = org_id
        self.user_id = str(user.id)
        self.role = user.role

    def can(self, *roles: UserRole) -> bool:
        return self.role in roles

    def require(self, *roles: UserRole) -> None:
        if not self.can(*roles):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Role '{self.role}' is not permitted for this action. Required: {[r.value for r in roles]}",
            )


async def get_current_user(
    credentials: Annotated[HTTPAuthorizationCredentials, Depends(bearer)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> CurrentUser:
    """Validate JWT and return the current user. Used on all auth-required routes."""
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Invalid or expired token",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        payload = decode_token(credentials.credentials)
        user_id: str = payload.get("sub", "")
        org_id: str = payload.get("org_id", "")
        if not user_id or not org_id:
            raise credentials_exception
    except JWTError:
        raise credentials_exception

    repo = UserRepository(db)
    user = await repo.get_by_id(user_id)
    if not user or not user.is_active:
        raise credentials_exception

    return CurrentUser(user=user, org_id=org_id)


# ── Role-specific dependencies (use these directly in route signatures) ────────

async def require_admin(current: Annotated[CurrentUser, Depends(get_current_user)]) -> CurrentUser:
    current.require(UserRole.admin)
    return current


async def require_campaign_manager(current: Annotated[CurrentUser, Depends(get_current_user)]) -> CurrentUser:
    current.require(UserRole.admin, UserRole.campaign_manager)
    return current


async def require_medical_reviewer(current: Annotated[CurrentUser, Depends(get_current_user)]) -> CurrentUser:
    current.require(UserRole.admin, UserRole.medical_reviewer)
    return current


async def require_rep(current: Annotated[CurrentUser, Depends(get_current_user)]) -> CurrentUser:
    current.require(UserRole.admin, UserRole.rep, UserRole.campaign_manager)
    return current


# ── Pagination ────────────────────────────────────────────────────────────────

class PaginationParams:
    def __init__(
        self,
        page: int = Query(1, ge=1, description="Page number (1-indexed)"),
        page_size: int = Query(25, ge=1, le=100, description="Items per page"),
    ):
        self.page = page
        self.page_size = page_size
        self.offset = (page - 1) * page_size
        self.limit = page_size


# ── Org scoping ───────────────────────────────────────────────────────────────
# Convenience type aliases for use in route signatures

AuthUser = Annotated[CurrentUser, Depends(get_current_user)]
AdminUser = Annotated[CurrentUser, Depends(require_admin)]
CampaignManagerUser = Annotated[CurrentUser, Depends(require_campaign_manager)]
MedicalReviewerUser = Annotated[CurrentUser, Depends(require_medical_reviewer)]
RepUser = Annotated[CurrentUser, Depends(require_rep)]
DB = Annotated[AsyncSession, Depends(get_db)]
Pagination = Annotated[PaginationParams, Depends(PaginationParams)]
