from datetime import datetime, timezone
from io import BytesIO
from types import SimpleNamespace
from unittest.mock import MagicMock
import uuid

from fastapi.testclient import TestClient
from PIL import Image
import pytest

from app.api.deps import get_current_user
from app.core.database import get_db
from app.main import app
from app.models.notification import Notification
from app.models.user import UserAvatar, UserProfile
from app.services.notifications import create_notification


def _make_png_bytes(width: int = 400, height: int = 300) -> bytes:
    img = Image.new("RGB", (width, height), color=(91, 33, 182))
    buf = BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def test_create_notification_helper_handles_errors_safely() -> None:
    mock_db = MagicMock()
    uid = uuid.uuid4()
    created = create_notification(
        user_id=uid,
        type="research_completed",
        title="  Research   report ready  ",
        message="Finished report.",
        link_url="/reports/123",
        db=mock_db,
    )
    assert created is not None
    assert created.title == "Research report ready"
    assert created.is_read is False
    mock_db.add.assert_called_once()
    mock_db.commit.assert_called_once()

    # Invalid UUID must never crash caller
    assert create_notification(
        user_id="not-a-uuid",
        type="system",
        title="Test",
        message="Body",
    ) is None


def test_notification_endpoints_crud_clear_all_and_user_isolation() -> None:
    user_a_id = uuid.uuid4()
    user_b_id = uuid.uuid4()
    now = datetime.now(timezone.utc)

    store: dict[uuid.UUID, Notification] = {
        n_id: Notification(
            id=n_id,
            user_id=owner,
            type=ntype,
            title=title,
            message=msg,
            link_url="/reports/1",
            is_read=is_read,
            created_at=now,
        )
        for n_id, owner, ntype, title, msg, is_read in [
            (uuid.uuid4(), user_a_id, "research_completed", "Report 1", "Done", False),
            (uuid.uuid4(), user_a_id, "document_ready", "Doc 1", "Ready", True),
            (uuid.uuid4(), user_b_id, "research_failed", "B Only", "Private", False),
        ]
    }
    a_unread_id = next(n.id for n in store.values() if n.user_id == user_a_id and not n.is_read)
    b_notif_id = next(n.id for n in store.values() if n.user_id == user_b_id)

    active_user_ref = {"user": SimpleNamespace(id=user_a_id, email="a@synaphex.ai", is_active=True)}

    class FakeSession:
        def scalars(self, stmt):
            # Inspect SQL params or filter stored notifications by active user
            uid = active_user_ref["user"].id
            items = [n for n in store.values() if n.user_id == uid]
            if "is_read IS false" in str(stmt):
                items = [n for n in items if not n.is_read]
            return SimpleNamespace(all=lambda: items)

        def scalar(self, stmt):
            sql = str(stmt)
            uid = active_user_ref["user"].id
            if "count(" in sql.lower():
                items = [n for n in store.values() if n.user_id == uid]
                if "is_read IS false" in sql:
                    items = [n for n in items if not n.is_read]
                return len(items)
            # Single notification lookup by (id, user_id)
            params = stmt.compile().params
            target_id = next((v for k, v in params.items() if "id" in k and v != uid), None)
            if target_id is None:
                return None
            cand = store.get(target_id)
            return cand if cand and cand.user_id == uid else None

        def execute(self, stmt):
            sql = str(stmt).lower()
            uid = active_user_ref["user"].id
            if sql.startswith("update"):
                cnt = 0
                for n in store.values():
                    if n.user_id == uid and not n.is_read:
                        n.is_read = True
                        cnt += 1
                return SimpleNamespace(rowcount=cnt)
            if sql.startswith("delete"):
                to_del = [nid for nid, n in store.items() if n.user_id == uid]
                for nid in to_del:
                    store.pop(nid, None)
                return SimpleNamespace(rowcount=len(to_del))
            return SimpleNamespace(rowcount=0)

        def delete(self, obj):
            store.pop(obj.id, None)

        def commit(self):
            return None

    fake_db = FakeSession()
    app.dependency_overrides[get_current_user] = lambda: active_user_ref["user"]
    app.dependency_overrides[get_db] = lambda: fake_db
    try:
        client = TestClient(app)

        # 1. List notifications for user A -> sees only 2 items, 1 unread
        r_list = client.get("/api/v1/notifications")
        assert r_list.status_code == 200
        body = r_list.json()
        assert body["total_count"] == 2
        assert body["unread_count"] == 1

        # 2. User A cannot mark or delete User B's notification
        assert client.patch(f"/api/v1/notifications/{b_notif_id}/read").status_code == 404
        assert client.delete(f"/api/v1/notifications/{b_notif_id}").status_code == 404

        # 3. Mark one read -> unread_count drops to 0
        r_read = client.patch(f"/api/v1/notifications/{a_unread_id}/read")
        assert r_read.status_code == 200
        assert r_read.json()["unread_count"] == 0

        # Add another unread notification for user A to test read-all & clear-all
        extra_id = uuid.uuid4()
        store[extra_id] = Notification(
            id=extra_id,
            user_id=user_a_id,
            type="system",
            title="New update",
            message="Details",
            is_read=False,
            created_at=now,
        )
        r_read_all = client.post("/api/v1/notifications/read-all")
        assert r_read_all.status_code == 200
        assert r_read_all.json()["updated_count"] == 1
        assert r_read_all.json()["unread_count"] == 0

        # 4. Single delete
        assert client.delete(f"/api/v1/notifications/{extra_id}").status_code == 200
        assert len([n for n in store.values() if n.user_id == user_a_id]) == 2

        # 5. Clear All deletes ONLY user A's notifications, leaving user B's intact
        r_clear = client.delete("/api/v1/notifications")
        assert r_clear.status_code == 200
        assert r_clear.json() == {"deleted_count": 2, "unread_count": 0}
        assert len([n for n in store.values() if n.user_id == user_a_id]) == 0
        assert b_notif_id in store
    finally:
        app.dependency_overrides.clear()


def test_profile_and_avatar_endpoints_validation_processing_and_isolation() -> None:
    user_id = uuid.uuid4()
    now = datetime.now(timezone.utc)
    fake_user = SimpleNamespace(
        id=user_id,
        email="dharm@synaphex.ai",
        full_name="Dharm",
        bio=None,
        role_title=None,
        organization=None,
        location=None,
        website_url=None,
        avatar_updated_at=None,
        created_at=now,
        profile=UserProfile(user_id=user_id, full_name="Dharm"),
    )
    avatars: dict[uuid.UUID, UserAvatar] = {}

    class FakeProfileSession:
        def scalar(self, stmt):
            sql = str(stmt).lower()
            if "count(" in sql:
                if "research_projects" in sql and "verified_claims" not in sql:
                    return 4
                if "documents" in sql:
                    return 2
                if "verified_claims" in sql:
                    return 19
                return 0
            if "user_profiles" in sql:
                return fake_user.profile
            return None

        def get(self, model, pk):
            if model is UserAvatar:
                return avatars.get(pk)
            return None

        def add(self, obj):
            if isinstance(obj, UserAvatar):
                avatars[obj.user_id] = obj

        def delete(self, obj):
            if isinstance(obj, UserAvatar):
                avatars.pop(obj.user_id, None)

        def commit(self):
            return None

        def refresh(self, obj):
            return None

    fake_db = FakeProfileSession()
    app.dependency_overrides[get_current_user] = lambda: fake_user
    app.dependency_overrides[get_db] = lambda: fake_db
    try:
        client = TestClient(app)

        # 1. GET /api/v1/profile returns initial null avatar_url + real counts
        r_get = client.get("/api/v1/profile")
        assert r_get.status_code == 200
        g_body = r_get.json()
        assert g_body["avatar_url"] is None
        assert g_body["full_name"] == "Dharm"
        assert g_body["total_investigations"] == 4
        assert g_body["saved_documents"] == 2
        assert g_body["verified_claims"] == 19

        # 2. PATCH /api/v1/profile rejects javascript: URL & keeps email read-only
        r_bad_url = client.patch(
            "/api/v1/profile",
            json={"website_url": "javascript:alert(1)"},
        )
        assert r_bad_url.status_code == 422

        r_patch = client.patch(
            "/api/v1/profile",
            json={
                "full_name": "  Aarav Mehta  ",
                "role_title": "  Staff Research Engineer ",
                "organization": " Synaphex ",
                "location": " Bengaluru ",
                "website_url": "https://synaphex.ai",
                "bio": "Building evidence-driven multi-agent systems.",
                "email": "attacker@evil.com",
            },
        )
        assert r_patch.status_code == 200
        p_body = r_patch.json()
        assert p_body["full_name"] == "Aarav Mehta"
        assert p_body["email"] == "dharm@synaphex.ai"
        assert p_body["role_title"] == "Staff Research Engineer"

        # 3. POST /api/v1/profile/avatar rejects SVG & fake extensions
        r_svg = client.post(
            "/api/v1/profile/avatar",
            files={"file": ("avatar.svg", b"<svg><script>alert(1)</script></svg>", "image/svg+xml")},
        )
        assert r_svg.status_code == 400

        r_fake = client.post(
            "/api/v1/profile/avatar",
            files={"file": ("avatar.png", b"not actually a png", "image/png")},
        )
        assert r_fake.status_code == 400

        # Rejects >5 MB file with 413
        r_huge = client.post(
            "/api/v1/profile/avatar",
            files={"file": ("big.png", b"A" * (5 * 1024 * 1024 + 128), "image/png")},
        )
        assert r_huge.status_code == 413

        # 4. Upload real PNG -> converted to 256x256 WebP
        png_data = _make_png_bytes(480, 320)
        r_up = client.post(
            "/api/v1/profile/avatar",
            files={"file": ("photo.png", png_data, "image/png")},
        )
        assert r_up.status_code == 200
        up_body = r_up.json()
        assert up_body["avatar_url"].startswith(f"/api/v1/profile/avatar/{user_id}?v=")

        # 5. GET /api/v1/profile/avatar/{user_id} serves 256x256 WebP with security headers
        r_img = client.get(f"/api/v1/profile/avatar/{user_id}")
        assert r_img.status_code == 200
        assert r_img.headers["content-type"] == "image/webp"
        assert r_img.headers["x-content-type-options"] == "nosniff"
        with Image.open(BytesIO(r_img.content)) as saved_img:
            assert saved_img.format == "WEBP"
            assert saved_img.size == (256, 256)

        # 6. DELETE /api/v1/profile/avatar removes photo and returns avatar_url: null
        r_del = client.delete("/api/v1/profile/avatar")
        assert r_del.status_code == 200
        assert r_del.json() == {"avatar_url": None}
        assert client.get(f"/api/v1/profile/avatar/{user_id}").status_code == 404
    finally:
        app.dependency_overrides.clear()
