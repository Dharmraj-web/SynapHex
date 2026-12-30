import asyncio
from datetime import datetime, timezone
from io import BytesIO
import uuid

from fastapi import APIRouter, Depends, File, HTTPException, Response, UploadFile, status
from PIL import Image, ImageOps, UnidentifiedImageError
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.database import get_db
from app.models.document import Document
from app.models.research import ResearchProject, VerifiedClaim
from app.models.user import User, UserAvatar, UserProfile
from app.schemas.profile import (
    AvatarDeleteResponse,
    AvatarUploadResponse,
    ProfileResponse,
    ProfileUpdateRequest,
)

router = APIRouter()

MAX_AVATAR_BYTES = 5 * 1024 * 1024  # 5 MB
ALLOWED_PIL_FORMATS = frozenset({"JPEG", "PNG", "WEBP"})
AVATAR_SIZE = (256, 256)


def build_avatar_url(user: User) -> str | None:
    """Return versioned avatar URL when user has an uploaded photo, else None."""
    ts = getattr(user, "avatar_updated_at", None)
    if ts is None:
        return None
    version = int(ts.timestamp())
    return f"/api/v1/profile/avatar/{user.id}?v={version}"


def _resolve_full_name(user: User) -> str | None:
    if getattr(user, "full_name", None):
        return user.full_name
    if getattr(user, "profile", None) and user.profile.full_name:
        return user.profile.full_name
    return None


def _resolve_role_title(user: User) -> str | None:
    if getattr(user, "role_title", None):
        return user.role_title
    if getattr(user, "profile", None) and user.profile.role:
        return user.profile.role
    return None


def _resolve_organization(user: User) -> str | None:
    if getattr(user, "organization", None):
        return user.organization
    if getattr(user, "profile", None) and user.profile.organization:
        return user.profile.organization
    return None


def _build_profile_response(db: Session, user: User) -> ProfileResponse:
    total_investigations = int(
        db.scalar(
            select(func.count(ResearchProject.id)).where(
                ResearchProject.user_id == user.id
            )
        )
        or 0
    )
    saved_documents = int(
        db.scalar(
            select(func.count(Document.id)).where(Document.user_id == user.id)
        )
        or 0
    )
    verified_claims = int(
        db.scalar(
            select(func.count(VerifiedClaim.id))
            .join(ResearchProject, VerifiedClaim.project_id == ResearchProject.id)
            .where(ResearchProject.user_id == user.id)
        )
        or 0
    )
    return ProfileResponse(
        id=str(user.id),
        email=user.email,
        full_name=_resolve_full_name(user),
        bio=getattr(user, "bio", None),
        role_title=_resolve_role_title(user),
        organization=_resolve_organization(user),
        location=getattr(user, "location", None),
        website_url=getattr(user, "website_url", None),
        avatar_url=build_avatar_url(user),
        avatar_updated_at=getattr(user, "avatar_updated_at", None),
        created_at=getattr(user, "created_at", None),
        total_investigations=total_investigations,
        saved_documents=saved_documents,
        verified_claims=verified_claims,
    )


def _process_avatar_bytes(raw_bytes: bytes) -> bytes:
    """Validate real image bytes, strip EXIF, center-crop 1:1, resize 256x256, and encode WebP."""
    if not raw_bytes:
        raise ValueError("Uploaded image file is empty.")

    try:
        with Image.open(BytesIO(raw_bytes)) as img:
            fmt = (img.format or "").upper()
            if fmt not in ALLOWED_PIL_FORMATS:
                raise ValueError(
                    f"Unsupported image format '{fmt or 'unknown'}'. Allowed formats: JPEG, PNG, WebP."
                )
            transposed = ImageOps.exif_transpose(img)
            # Convert to RGBA/RGB cleanly (strip palette artifacts & EXIF metadata)
            if transposed.mode in ("RGBA", "LA") or (
                transposed.mode == "P" and "transparency" in transposed.info
            ):
                converted = transposed.convert("RGBA")
            else:
                converted = transposed.convert("RGB")

            width, height = converted.size
            if width <= 0 or height <= 0:
                raise ValueError("Invalid image dimensions.")
            side = min(width, height)
            left = (width - side) // 2
            top = (height - side) // 2
            cropped = converted.crop((left, top, left + side, top + side))
            resized = cropped.resize(AVATAR_SIZE, Image.Resampling.LANCZOS)

            out_buf = BytesIO()
            resized.save(out_buf, format="WEBP", quality=85, method=4)
            return out_buf.getvalue()
    except (UnidentifiedImageError, OSError) as exc:
        raise ValueError("Invalid or corrupted image file. Upload a valid JPEG, PNG, or WebP image.") from exc


@router.get("", response_model=ProfileResponse)
def get_profile(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ProfileResponse:
    """Return the authenticated user's profile fields, avatar URL, and account statistics."""
    return _build_profile_response(db, current_user)


@router.patch("", response_model=ProfileResponse)
def update_profile(
    payload: ProfileUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ProfileResponse:
    """Update editable profile metadata for the current authenticated user."""
    fields_set = payload.model_fields_set

    if "full_name" in fields_set:
        current_user.full_name = payload.full_name
    if "bio" in fields_set:
        current_user.bio = payload.bio
    if "role_title" in fields_set:
        current_user.role_title = payload.role_title
    if "organization" in fields_set:
        current_user.organization = payload.organization
    if "location" in fields_set:
        current_user.location = payload.location
    if "website_url" in fields_set:
        current_user.website_url = payload.website_url

    # Keep companion UserProfile row synchronized if present
    profile = db.scalar(
        select(UserProfile).where(UserProfile.user_id == current_user.id)
    )
    if profile is None:
        profile = UserProfile(
            user_id=current_user.id,
            full_name=current_user.full_name,
            role=current_user.role_title,
            organization=current_user.organization,
        )
        db.add(profile)
    else:
        if "full_name" in fields_set:
            profile.full_name = payload.full_name
        if "role_title" in fields_set:
            profile.role = payload.role_title
        if "organization" in fields_set:
            profile.organization = payload.organization

    db.commit()
    db.refresh(current_user)
    return _build_profile_response(db, current_user)


@router.post("/avatar", response_model=AvatarUploadResponse)
async def upload_avatar(
    file: UploadFile = File(...),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> AvatarUploadResponse:
    """Validate, optimize (256x256 WebP), and persist a profile avatar for the current user."""
    raw_chunks: list[bytes] = []
    total_bytes = 0
    while True:
        chunk = await file.read(1024 * 1024)
        if not chunk:
            break
        total_bytes += len(chunk)
        if total_bytes > MAX_AVATAR_BYTES:
            raise HTTPException(
                status_code=status.HTTP_413_CONTENT_TOO_LARGE,
                detail="Profile picture exceeds the 5 MB maximum size limit.",
            )
        raw_chunks.append(chunk)

    raw_bytes = b"".join(raw_chunks)
    if not raw_bytes:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Uploaded image file is empty.",
        )

    try:
        webp_bytes = await asyncio.to_thread(_process_avatar_bytes, raw_bytes)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc

    now = datetime.now(timezone.utc)
    avatar_row = db.get(UserAvatar, current_user.id)
    if avatar_row is None:
        avatar_row = UserAvatar(
            user_id=current_user.id,
            content_type="image/webp",
            image_bytes=webp_bytes,
            updated_at=now,
        )
        db.add(avatar_row)
    else:
        avatar_row.content_type = "image/webp"
        avatar_row.image_bytes = webp_bytes
        avatar_row.updated_at = now

    current_user.avatar_updated_at = now
    db.commit()

    return AvatarUploadResponse(
        avatar_url=build_avatar_url(current_user) or f"/api/v1/profile/avatar/{current_user.id}",
        avatar_updated_at=now,
    )


@router.get("/avatar/{user_id}")
def get_user_avatar(
    user_id: uuid.UUID,
    db: Session = Depends(get_db),
) -> Response:
    """Serve stored WebP avatar bytes with immutable caching and nosniff headers."""
    avatar_row = db.get(UserAvatar, user_id)
    if avatar_row is None or not avatar_row.image_bytes:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Avatar not found.",
        )

    etag = f'"{int(avatar_row.updated_at.timestamp())}"'
    return Response(
        content=bytes(avatar_row.image_bytes),
        media_type=avatar_row.content_type or "image/webp",
        headers={
            "Cache-Control": "public, max-age=31536000, immutable",
            "ETag": etag,
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.delete("/avatar", response_model=AvatarDeleteResponse)
def delete_avatar(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> AvatarDeleteResponse:
    """Remove the current user's uploaded avatar and restore first-letter fallback."""
    avatar_row = db.get(UserAvatar, current_user.id)
    if avatar_row is not None:
        db.delete(avatar_row)
    current_user.avatar_updated_at = None
    db.commit()
    return AvatarDeleteResponse(avatar_url=None)
