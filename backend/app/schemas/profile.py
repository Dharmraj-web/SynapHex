from datetime import datetime
from urllib.parse import urlparse

from pydantic import BaseModel, ConfigDict, Field, field_validator


class ProfileStats(BaseModel):
    """Real account activity counts returned alongside profile info."""

    total_investigations: int = 0
    saved_documents: int = 0
    verified_claims: int = 0


class ProfileResponse(BaseModel):
    """Full user profile payload including lightweight avatar URL and account stats."""

    model_config = ConfigDict(from_attributes=True)

    id: str
    email: str
    full_name: str | None = None
    bio: str | None = None
    role_title: str | None = None
    organization: str | None = None
    location: str | None = None
    website_url: str | None = None
    avatar_url: str | None = None
    avatar_updated_at: datetime | None = None
    created_at: datetime | None = None
    total_investigations: int = 0
    saved_documents: int = 0
    verified_claims: int = 0


class ProfileUpdateRequest(BaseModel):
    """Validated payload for updating editable user profile fields."""

    full_name: str | None = Field(default=None, max_length=150)
    bio: str | None = Field(default=None, max_length=300)
    role_title: str | None = Field(default=None, max_length=80)
    organization: str | None = Field(default=None, max_length=100)
    location: str | None = Field(default=None, max_length=100)
    website_url: str | None = Field(default=None, max_length=255)

    @field_validator("full_name")
    @classmethod
    def validate_full_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        trimmed = value.strip()
        if not trimmed:
            raise ValueError("Full name cannot be blank.")
        return trimmed

    @field_validator("bio", "role_title", "organization", "location")
    @classmethod
    def normalize_optional_text(cls, value: str | None) -> str | None:
        if value is None:
            return None
        trimmed = value.strip()
        return trimmed or None

    @field_validator("website_url")
    @classmethod
    def validate_website_url(cls, value: str | None) -> str | None:
        if value is None:
            return None
        trimmed = value.strip()
        if not trimmed:
            return None
        parsed = urlparse(trimmed)
        if parsed.scheme.lower() not in {"http", "https"} or not parsed.netloc:
            raise ValueError("Website URL must start with http:// or https://.")
        return trimmed


class AvatarUploadResponse(BaseModel):
    """Response returned after optimizing and storing a user's avatar."""

    avatar_url: str
    avatar_updated_at: datetime


class AvatarDeleteResponse(BaseModel):
    """Response returned after removing a user's avatar."""

    avatar_url: str | None = None
