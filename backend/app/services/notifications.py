import logging
import uuid

from sqlalchemy.orm import Session, sessionmaker

from app.core.database import SessionLocal, get_engine
from app.models.notification import ALLOWED_NOTIFICATION_TYPES, Notification

logger = logging.getLogger(__name__)


def _open_short_session() -> Session:
    if SessionLocal.kw.get("bind") is None:
        factory = sessionmaker(
            autocommit=False,
            autoflush=False,
            bind=get_engine(),
        )
        return factory()
    return SessionLocal()


def create_notification(
    *,
    user_id: str | uuid.UUID,
    type: str,
    title: str,
    message: str,
    link_url: str | None = None,
    db: Session | None = None,
) -> Notification | None:
    """Persist a user notification safely without ever crashing the caller workflow."""
    try:
        user_uuid = user_id if isinstance(user_id, uuid.UUID) else uuid.UUID(str(user_id))
    except (ValueError, TypeError):
        return None

    notif_type = type.strip() if type in ALLOWED_NOTIFICATION_TYPES else "system"
    clean_title = " ".join(title.split())[:160] or "Notification"
    clean_message = message.strip()[:1000] or clean_title
    clean_link = link_url.strip()[:255] if isinstance(link_url, str) and link_url.strip() else None

    own_session = db is None
    session = _open_short_session() if own_session else db
    try:
        item = Notification(
            user_id=user_uuid,
            type=notif_type,
            title=clean_title,
            message=clean_message,
            link_url=clean_link,
            is_read=False,
        )
        session.add(item)
        session.commit()
        session.refresh(item)
        return item
    except Exception as exc:
        logger.warning("Failed to persist notification (%s): %s", notif_type, exc)
        try:
            session.rollback()
        except Exception:
            pass
        return None
    finally:
        if own_session:
            session.close()
