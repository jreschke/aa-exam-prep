from unittest.mock import AsyncMock
from uuid import uuid4

from fastapi.testclient import TestClient

from app.auth import get_current_user_id
from app.db import get_db
from app.main import app


def test_viewer_grants_are_admin_only():
    client = TestClient(app)
    path = "/admin/presentation-access"
    user = str(uuid4())
    assert client.get(path).status_code == 401
    assert client.get(f"/presentations/{user}/{'a'*64}").status_code == 401
    app.dependency_overrides[get_current_user_id] = lambda: user
    app.dependency_overrides[get_db] = lambda: AsyncMock()
    try:
        assert client.get(path).status_code == 403
        assert client.put(f"{path}/{user}", json={"approved": True}).status_code == 403
    finally:
        app.dependency_overrides.pop(get_current_user_id)
        app.dependency_overrides.pop(get_db)
