import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from app.api.deps import get_current_user
from app.api.v1.profile import (
    _resolve_full_name,
    _resolve_organization,
    _resolve_role_title,
    build_avatar_url,
)
from app.core.database import get_db
from app.core.security import (
    create_access_token,
    hash_password_async,
    verify_password_async,
)
from app.models.user import User, UserProfile
from app.schemas.auth import (
    AuthResponse,
    LoginRequest,
    RegisterRequest,
    UserResponse,
)

router = APIRouter()


def _to_user_response(user: User) -> UserResponse:
    return UserResponse(
        id=str(user.id),
        email=user.email,
        full_name=_resolve_full_name(user),
        avatar_url=build_avatar_url(user),
        role_title=_resolve_role_title(user),
        organization=_resolve_organization(user),
        location=getattr(user, "location", None),
        bio=getattr(user, "bio", None),
        website_url=getattr(user, "website_url", None),
        avatar_updated_at=getattr(user, "avatar_updated_at", None),
        created_at=getattr(user, "created_at", None),
    )


@router.post(
    "/register",
    response_model=AuthResponse,
    status_code=status.HTTP_201_CREATED,
)
async def register_user(
    payload: RegisterRequest,
    db: Session = Depends(get_db),
) -> AuthResponse:
    """Register a new user account and profile in a single DB commit with thread-offloaded bcrypt."""
    normalized_email = payload.email.strip().lower()
    password_hash = await hash_password_async(payload.password)

    user_id = uuid.uuid4()
    user = User(
        id=user_id,
        email=normalized_email,
        password_hash=password_hash,
        full_name=payload.full_name,
        is_active=True,
    )
    profile = UserProfile(
        user=user,
        full_name=payload.full_name,
    )
    db.add(user)
    db.add(profile)

    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists.",
        ) from exc

    token = create_access_token(str(user_id))
    return AuthResponse(
        access_token=token,
        token_type="bearer",
        user=_to_user_response(user),
    )


@router.post("/login", response_model=AuthResponse)
async def login_user(
    payload: LoginRequest,
    db: Session = Depends(get_db),
) -> AuthResponse:
    """Authenticate user credentials via thread-offloaded bcrypt and return JWT + profile."""
    normalized_email = payload.email.strip().lower()
    user = db.scalar(
        select(User)
        .options(joinedload(User.profile))
        .where(User.email == normalized_email)
    )

    password_ok = (
        await verify_password_async(payload.password, user.password_hash)
        if user is not None and user.is_active
        else False
    )

    if user is None or not user.is_active or not password_ok:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password",
        )

    token = create_access_token(str(user.id))
    return AuthResponse(
        access_token=token,
        token_type="bearer",
        user=_to_user_response(user),
    )


@router.get("/me", response_model=UserResponse)
def get_me(current_user: User = Depends(get_current_user)) -> UserResponse:
    """Return the currently authenticated user's profile."""
    return _to_user_response(current_user)
