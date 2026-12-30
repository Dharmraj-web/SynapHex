from datetime import datetime

from pydantic import BaseModel, ConfigDict


class NotificationItemResponse(BaseModel):
    """Serialized notification record."""

    model_config = ConfigDict(from_attributes=True)

    id: str
    type: str
    title: str
    message: str
    link_url: str | None = None
    is_read: bool
    created_at: datetime


class NotificationListResponse(BaseModel):
    """Paginated notification list with unread and total counts."""

    items: list[NotificationItemResponse]
    unread_count: int
    total_count: int


class NotificationReadResponse(BaseModel):
    """Response returned when marking one notification as read."""

    id: str
    is_read: bool
    unread_count: int


class NotificationReadAllResponse(BaseModel):
    """Response returned when marking all notifications as read."""

    updated_count: int
    unread_count: int = 0


class NotificationClearResponse(BaseModel):
    """Response returned when clearing all notifications for a user."""

    deleted_count: int
    unread_count: int = 0


class NotificationDeleteResponse(BaseModel):
    """Response returned when deleting a single notification."""

    deleted: bool
    unread_count: int
