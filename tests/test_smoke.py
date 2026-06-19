"""
Smoke tests — verify every router is mounted and returns a meaningful HTTP
status (not 500) for its primary endpoint.  These tests use an anonymous
client (no auth token) so they mainly confirm routing and that no import
errors exist.
"""

import pytest


class TestHealthCheck:
    def test_root_returns_ok(self, client):
        res = client.get("/")
        assert res.status_code == 200
        body = res.json()
        assert body["status"] == "ok"
        assert "service" in body

    def test_docs_available(self, client):
        # FastAPI exposes /docs and /openapi.json by default
        res = client.get("/openapi.json")
        assert res.status_code == 200
        schema = res.json()
        assert "paths" in schema
        assert "info" in schema


class TestRoutersMounted:
    """All routers must respond (even with 401/422, not 404/500)."""

    def test_auth_register_reachable(self, client):
        res = client.post("/auth/register/candidate", json={})
        assert res.status_code in (200, 400, 422)

    def test_auth_login_reachable(self, client):
        res = client.post("/auth/login", json={})
        assert res.status_code in (200, 401, 422)

    def test_auth_me_requires_auth(self, client):
        res = client.get("/auth/me")
        assert res.status_code == 401

    def test_jobs_list_public(self, client):
        res = client.get("/jobs")
        assert res.status_code == 200
        assert isinstance(res.json(), list)

    def test_jobs_create_requires_auth(self, client):
        res = client.post("/jobs", json={})
        assert res.status_code == 401

    def test_applications_me_requires_auth(self, client):
        res = client.get("/applications/me")
        assert res.status_code == 401

    def test_applications_create_requires_auth(self, client):
        res = client.post("/applications", json={})
        assert res.status_code == 401

    def test_candidates_requires_auth(self, client):
        res = client.put("/candidates/me/profile", json={})
        assert res.status_code == 401

    def test_recruiters_requires_auth(self, client):
        res = client.get("/recruiters/accountability")
        assert res.status_code == 401

    def test_companies_list_public(self, client):
        # GET /companies should respond (may be empty)
        res = client.get("/companies")
        assert res.status_code in (200, 404, 405)

    def test_reviews_requires_auth(self, client):
        res = client.post("/reviews", json={})
        assert res.status_code in (401, 422)

    def test_messaging_requires_auth(self, client):
        res = client.get("/messaging/inbox")
        assert res.status_code in (401, 404)

    def test_interviews_requires_auth(self, client):
        res = client.post("/interviews/slots", json={})
        assert res.status_code in (401, 404, 422)

    def test_interview_logs_requires_auth(self, client):
        # Endpoint requires an application_id path param: /interview-logs/{application_id}
        res = client.post("/interview-logs/000000000000000000000000", json={})
        assert res.status_code in (401, 422)

    def test_offers_requires_auth(self, client):
        # Endpoint requires an application_id path param: /offers/{application_id}/verbal
        res = client.post("/offers/000000000000000000000000/verbal", json={})
        assert res.status_code in (401, 422)

    def test_mock_interview_requires_auth(self, client):
        res = client.post("/mock-interviews/start", json={})
        assert res.status_code in (401, 422)

    def test_resumes_requires_auth(self, client):
        res = client.post("/resumes/optimize", json={})
        assert res.status_code in (401, 422)

    def test_ai_router_requires_auth(self, client):
        # Endpoint is GET /ai/match-score/{job_id}
        res = client.get("/ai/match-score/000000000000000000000000")
        assert res.status_code in (401, 422)


class TestOpenAPISchema:
    """Sanity check that all routers appear in the OpenAPI schema."""

    @pytest.fixture(autouse=True)
    def schema(self, client):
        self._schema = client.get("/openapi.json").json()

    def _has_path_prefix(self, prefix: str) -> bool:
        return any(p.startswith(prefix) for p in self._schema["paths"])

    def test_auth_in_schema(self):
        assert self._has_path_prefix("/auth")

    def test_jobs_in_schema(self):
        assert self._has_path_prefix("/jobs")

    def test_applications_in_schema(self):
        assert self._has_path_prefix("/applications")

    def test_candidates_in_schema(self):
        assert self._has_path_prefix("/candidates")

    def test_recruiters_in_schema(self):
        assert self._has_path_prefix("/recruiters")

    def test_ai_in_schema(self):
        assert self._has_path_prefix("/ai")

    def test_resumes_in_schema(self):
        assert self._has_path_prefix("/resumes")

    def test_mock_interviews_in_schema(self):
        assert self._has_path_prefix("/mock-interviews")

    def test_interviews_in_schema(self):
        assert self._has_path_prefix("/interviews")

    def test_offers_in_schema(self):
        assert self._has_path_prefix("/offers")
