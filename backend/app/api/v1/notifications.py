import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.database import get_db
from app.models.notification import Notification
from app.models.user import User
from app.schemas.notification import (
    NotificationClearResponse,
    NotificationDeleteResponse,
    NotificationItemResponse,
    NotificationListResponse,
    NotificationReadAllResponse,
    NotificationReadResponse,
)

router = APIRouter()


def _serialize_notification(row: Notification) -> NotificationItemResponse:
    return NotificationItemResponse(
        id=str(row.id),
        type=row.type,
        title=row.title,
        message=row.message,
        link_url=row.link_url,
        is_read=bool(row.is_read),
        created_at=row.created_at,
    )


def _count_unread(db: Session, user_id: uuid.UUID) -> int:
    return int(
        db.scalar(
            select(func.count(Notification.id)).where(
                Notification.user_id == user_id,
                Notification.is_read.is_(False),
            )
        )
        or 0
    )


@router.get("", response_model=NotificationListResponse)
def list_notifications(
    limit: int = Query(default=30, ge=1, le=100),
    unread_only: bool = Query(default=False),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> NotificationListResponse:
    """List user-scoped notifications sorted newest-first with unread and total counts."""
    stmt = select(Notification).where(Notification.user_id == current_user.id)
    if unread_only:
        stmt = stmt.where(Notification.is_read.is_(False))
    rows = db.scalars(
        stmt.order_by(Notification.created_at.desc()).limit(limit)
    ).all()

    total_count = int(
        db.scalar(
            select(func.count(Notification.id)).where(
                Notification.user_id == current_user.id
            )
        )
        or 0
    )
    unread_count = _count_unread(db, current_user.id)

    return NotificationListResponse(
        items=[_serialize_notification(r) for r in rows],
        unread_count=unread_count,
        total_count=total_count,
    )


@router.patch("/{notification_id}/read", response_model=NotificationReadResponse)
def mark_notification_read(
    notification_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> NotificationReadResponse:
    """Mark a single notification owned by the current user as read."""
    item = db.scalar(
        select(Notification).where(
            Notification.id == notification_id,
            Notification.user_id == current_user.id,
        )
    )
    if item is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Notification not found.",
        )

    if not item.is_read:
        item.is_read = True
        db.commit()

    return NotificationReadResponse(
        id=str(item.id),
        is_read=True,
        unread_count=_count_unread(db, current_user.id),
    )


@router.post("/read-all", response_model=NotificationReadAllResponse)
def mark_all_notifications_read(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> NotificationReadAllResponse:
    """Mark all unread notifications for the current user as read."""
    result = db.execute(
        update(Notification)
        .where(
            Notification.user_id == current_user.id,
            Notification.is_read.is_(False),
        )
        .values(is_read=True)
    )
    db.commit()
    return NotificationReadAllResponse(
        updated_count=int(getattr(result, "rowcount", 0) or 0),
        unread_count=0,
    )


@router.delete("/{notification_id}", response_model=NotificationDeleteResponse)
def delete_notification(
    notification_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> NotificationDeleteResponse:
    """Delete a single notification owned by the current user."""
    item = db.scalar(
        select(Notification).where(
            Notification.id == notification_id,
            Notification.user_id == current_user.id,
        )
    )
    if item is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Notification not found.",
        )
    db.delete(item)
    db.commit()
    return NotificationDeleteResponse(
        deleted=True,
        unread_count=_count_unread(db, current_user.id),
    )


@router.delete("", response_model=NotificationClearResponse)
def clear_all_notifications(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> NotificationClearResponse:
    """Permanently delete all notifications belonging to the current user."""
    result = db.execute(
        delete(Notification).where(Notification.user_id == current_user.id)
    )
    db.commit()
    return NotificationClearResponse(
        deleted_count=int(getattr(result, "rowcount", 0) or 0),
        unread_count=0,
    )
