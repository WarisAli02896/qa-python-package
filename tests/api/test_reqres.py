"""
ReqRes.in API tests using requests.
Base URL: https://reqres.in/api

Uses x-api-key header for authenticated access (set REQRES_API_KEY env to override).
"""
import os
import pytest
import requests

BASE_URL = "https://reqres.in/api"

# API key: use REQRES_API_KEY env or default (reqres.in test key)
API_KEY = os.environ.get("REQRES_API_KEY", "reqres_df796ba4a23e4710b792ca512255d586")

SESSION = requests.Session()
SESSION.headers.update({
    "User-Agent": "Mozilla/5.0 (compatible; ReqRes-API-Test/1.0)",
    "x-api-key": API_KEY,
})


class TestReqResUsers:
    """Tests for /api/users endpoints."""

    def test_get_users_list(self):
        """GET /api/users - list users (page 1)."""
        resp = SESSION.get(f"{BASE_URL}/users", params={"page": 1}, timeout=10)
        assert resp.status_code == 200
        data = resp.json()
        assert "data" in data
        assert isinstance(data["data"], list)
        assert "page" in data
        assert data["page"] == 1

    def test_get_users_page_2(self):
        """GET /api/users?page=2 - list users page 2."""
        resp = SESSION.get(f"{BASE_URL}/users", params={"page": 2}, timeout=10)
        assert resp.status_code == 200
        data = resp.json()
        assert data.get("page") == 2
        assert "data" in data

    def test_get_single_user(self):
        """GET /api/users/2 - fetch single user."""
        resp = SESSION.get(f"{BASE_URL}/users/2", timeout=10)
        assert resp.status_code == 200
        data = resp.json()
        assert "data" in data
        assert data["data"]["id"] == 2
        assert "email" in data["data"]
        assert "first_name" in data["data"]

    def test_get_single_user_not_found(self):
        """GET /api/users/23 - returns 404 (reqres known behaviour)."""
        resp = SESSION.get(f"{BASE_URL}/users/23", timeout=10)
        assert resp.status_code == 404

    def test_create_user(self):
        """POST /api/users - create user."""
        payload = {"name": "morpheus", "job": "leader"}
        resp = SESSION.post(f"{BASE_URL}/users", json=payload, timeout=10)
        assert resp.status_code == 201
        data = resp.json()
        assert data.get("name") == "morpheus"
        assert data.get("job") == "leader"
        assert "id" in data
        assert "createdAt" in data

    def test_update_user_put(self):
        """PUT /api/users/2 - full update."""
        payload = {"name": "morpheus", "job": "zion resident"}
        resp = SESSION.put(f"{BASE_URL}/users/2", json=payload, timeout=10)
        assert resp.status_code == 200
        data = resp.json()
        assert data.get("job") == "zion resident"

    def test_update_user_patch(self):
        """PATCH /api/users/2 - partial update."""
        payload = {"job": "engineer"}
        resp = SESSION.patch(f"{BASE_URL}/users/2", json=payload, timeout=10)
        assert resp.status_code == 200
        data = resp.json()
        assert data.get("job") == "engineer"

    def test_delete_user(self):
        """DELETE /api/users/2 - returns 204."""
        resp = SESSION.delete(f"{BASE_URL}/users/2", timeout=10)
        assert resp.status_code == 204
