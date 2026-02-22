"""User model."""
import enum
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy import String, Boolean
from app.core.database import Base, TimestampMixin, new_uuid
from sqlalchemy.dialects.postgresql import UUID

class UserRole(str, enum.Enum):
    admin = "admin"
    campaign_manager = "campaign_manager"
    medical_reviewer = "medical_reviewer"
    analyst = "analyst"
    rep = "rep"
    viewer = "viewer"

class User(Base, TimestampMixin):
    __tablename__ = "users"
    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=new_uuid)
    email: Mapped[str] = mapped_column(String(255), unique=True, nullable=False)
    full_name: Mapped[str] = mapped_column(String(255), nullable=False)
    hashed_password: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[UserRole] = mapped_column(default=UserRole.viewer)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    org_id: Mapped[str] = mapped_column(UUID(as_uuid=False), nullable=False)
