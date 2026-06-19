"""
Applications router tests — apply, list, analytics, status updates,
and access-control checks.
"""

import uuid
from tests.conftest import make_job_payload


def _post_job(client, recruiter_headers):
    """Helper: create a job and return its id."""
    res = client.post("/jobs", json=make_job_payload(), headers=recruiter_headers)
    assert res.status_code == 200, res.text
    return res.json()["id"]


def _apply(client, candidate_headers, job_id):
    """Helper: submit a valid application."""
    return client.post("/applications", json={
        "job_id": job_id,
        "micro_screen_answers": [
            "Yes, I have Python experience.",
            "Yes, I can start within 30 days.",
        ],
        "referral": False,
        "skill_test_answers": [],
    }, headers=candidate_headers)


class TestApplyToJob:
    def test_candidate_can_apply(self, client, auth_headers_candidate, auth_headers_recruiter):
        job_id = _post_job(client, auth_headers_recruiter)
        res = _apply(client, auth_headers_candidate, job_id)
        assert res.status_code == 200
        body = res.json()
        assert body["job_id"] == job_id
        assert body["status"] == "applied"
        assert body["match_score"] == 80  # from our stub

    def test_unauthenticated_cannot_apply(self, client, auth_headers_recruiter):
        job_id = _post_job(client, auth_headers_recruiter)
        res = client.post("/applications", json={
            "job_id": job_id,
            "micro_screen_answers": ["A", "B"],
        })
        assert res.status_code == 401

    def test_recruiter_cannot_apply(self, client, auth_headers_recruiter):
        job_id = _post_job(client, auth_headers_recruiter)
        res = _apply(client, auth_headers_recruiter, job_id)
        assert res.status_code == 403

    def test_duplicate_application_rejected(self, client, auth_headers_candidate, auth_headers_recruiter):
        job_id = _post_job(client, auth_headers_recruiter)
        _apply(client, auth_headers_candidate, job_id)
        res = _apply(client, auth_headers_candidate, job_id)
        assert res.status_code == 400
        assert "already applied" in res.json()["detail"].lower()

    def test_apply_to_nonexistent_job_returns_404(self, client, auth_headers_candidate):
        res = _apply(client, auth_headers_candidate, "000000000000000000000000")
        assert res.status_code == 404

    def test_wrong_number_of_micro_screen_answers(self, client, auth_headers_candidate, auth_headers_recruiter):
        job_id = _post_job(client, auth_headers_recruiter)
        res = client.post("/applications", json={
            "job_id": job_id,
            "micro_screen_answers": ["Only one answer"],
        }, headers=auth_headers_candidate)
        assert res.status_code == 400
        assert "micro-screen" in res.json()["detail"].lower()

    def test_application_stored_with_match_score(self, client, auth_headers_recruiter):
        """Candidate application should include the AI match score from the stub (80)."""
        email = f"resume_{uuid.uuid4().hex[:8]}@test.com"
        reg_res = client.post("/auth/register/candidate", json={
            "email": email, "password": "pw1234", "full_name": "Resume Guy",
        })
        token = reg_res.json()["access_token"]
        headers = {"Authorization": f"Bearer {token}"}
        client.put("/candidates/me/profile", json={"resume_text": "I am a great developer."}, headers=headers)

        job_id = _post_job(client, auth_headers_recruiter)
        res = _apply(client, headers, job_id)
        assert res.status_code == 200
        body = res.json()
        assert body["match_score"] == 80
        assert body["status"] == "applied"


class TestMyApplications:
    def test_empty_initially(self, client, auth_headers_candidate):
        res = client.get("/applications/me", headers=auth_headers_candidate)
        assert res.status_code == 200
        assert res.json() == []

    def test_applied_job_appears(self, client, auth_headers_candidate, auth_headers_recruiter):
        job_id = _post_job(client, auth_headers_recruiter)
        _apply(client, auth_headers_candidate, job_id)
        res = client.get("/applications/me", headers=auth_headers_candidate)
        assert res.status_code == 200
        assert len(res.json()) == 1
        assert res.json()[0]["job_id"] == job_id

    def test_recruiter_cannot_access_my_applications(self, client, auth_headers_recruiter):
        res = client.get("/applications/me", headers=auth_headers_recruiter)
        assert res.status_code == 403

    def test_unauthenticated_returns_401(self, client):
        res = client.get("/applications/me")
        assert res.status_code == 401


class TestApplicationAnalytics:
    def test_analytics_empty(self, client, auth_headers_candidate):
        res = client.get("/applications/me/analytics", headers=auth_headers_candidate)
        assert res.status_code == 200
        body = res.json()
        assert body["total_applications"] == 0
        assert body["response_rate"] == 0.0
        assert "suggestions" in body

    def test_analytics_after_applying(self, client, auth_headers_candidate, auth_headers_recruiter):
        job_id = _post_job(client, auth_headers_recruiter)
        _apply(client, auth_headers_candidate, job_id)
        res = client.get("/applications/me/analytics", headers=auth_headers_candidate)
        assert res.status_code == 200
        body = res.json()
        assert body["total_applications"] == 1
        assert body["by_status"]["applied"] == 1

    def test_analytics_unauthenticated_returns_401(self, client):
        res = client.get("/applications/me/analytics")
        assert res.status_code == 401


class TestUpdateApplicationStatus:
    def _setup(self, client, auth_headers_candidate, auth_headers_recruiter):
        """Post a job, apply, and return (job_id, application_id)."""
        job_id = _post_job(client, auth_headers_recruiter)
        app_res = _apply(client, auth_headers_candidate, job_id)
        return job_id, app_res.json()["id"]

    def test_recruiter_can_move_to_under_review(self, client, auth_headers_candidate, auth_headers_recruiter):
        _, app_id = self._setup(client, auth_headers_candidate, auth_headers_recruiter)
        res = client.put(f"/applications/{app_id}/status",
                         json={"status": "under_review"},
                         headers=auth_headers_recruiter)
        assert res.status_code == 200
        assert res.json()["status"] == "under_review"

    def test_recruiter_can_shortlist(self, client, auth_headers_candidate, auth_headers_recruiter):
        _, app_id = self._setup(client, auth_headers_candidate, auth_headers_recruiter)
        res = client.put(f"/applications/{app_id}/status",
                         json={"status": "shortlisted"},
                         headers=auth_headers_recruiter)
        assert res.status_code == 200
        assert res.json()["status"] == "shortlisted"

    def test_recruiter_can_reject_with_reason(self, client, auth_headers_candidate, auth_headers_recruiter):
        _, app_id = self._setup(client, auth_headers_candidate, auth_headers_recruiter)
        res = client.put(f"/applications/{app_id}/status", json={
            "status": "rejected",
            "rejection_reason": "experience_mismatch",
        }, headers=auth_headers_recruiter)
        assert res.status_code == 200
        body = res.json()
        assert body["status"] == "rejected"
        assert body["rejection_reason"] == "experience_mismatch"
        assert body["rejection_feedback_for_candidate"] is not None

    def test_reject_without_reason_returns_400(self, client, auth_headers_candidate, auth_headers_recruiter):
        _, app_id = self._setup(client, auth_headers_candidate, auth_headers_recruiter)
        res = client.put(f"/applications/{app_id}/status",
                         json={"status": "rejected"},
                         headers=auth_headers_recruiter)
        assert res.status_code == 400

    def test_invalid_status_returns_400(self, client, auth_headers_candidate, auth_headers_recruiter):
        _, app_id = self._setup(client, auth_headers_candidate, auth_headers_recruiter)
        res = client.put(f"/applications/{app_id}/status",
                         json={"status": "flying"},
                         headers=auth_headers_recruiter)
        assert res.status_code == 400

    def test_candidate_cannot_update_status(self, client, auth_headers_candidate, auth_headers_recruiter):
        _, app_id = self._setup(client, auth_headers_candidate, auth_headers_recruiter)
        res = client.put(f"/applications/{app_id}/status",
                         json={"status": "hired"},
                         headers=auth_headers_candidate)
        assert res.status_code == 403

    def test_wrong_recruiter_cannot_update_status(self, client, auth_headers_candidate, auth_headers_recruiter):
        _, app_id = self._setup(client, auth_headers_candidate, auth_headers_recruiter)
        # Register a different recruiter
        r2 = client.post("/auth/register/recruiter", json={
            "email": f"r_{uuid.uuid4().hex[:8]}@test.com",
            "password": "pw1234", "full_name": "R2",
            "company_name": f"OtherCo_{uuid.uuid4().hex[:6]}",
        })
        token2 = r2.json()["access_token"]
        res = client.put(f"/applications/{app_id}/status",
                         json={"status": "under_review"},
                         headers={"Authorization": f"Bearer {token2}"})
        assert res.status_code == 403


class TestApplicationsForJob:
    def test_recruiter_can_view_applicants(self, client, auth_headers_candidate, auth_headers_recruiter):
        job_id = _post_job(client, auth_headers_recruiter)
        _apply(client, auth_headers_candidate, job_id)
        res = client.get(f"/applications/job/{job_id}", headers=auth_headers_recruiter)
        assert res.status_code == 200
        assert len(res.json()) == 1

    def test_candidate_cannot_view_applicants(self, client, auth_headers_candidate, auth_headers_recruiter):
        job_id = _post_job(client, auth_headers_recruiter)
        res = client.get(f"/applications/job/{job_id}", headers=auth_headers_candidate)
        assert res.status_code == 403

    def test_wrong_recruiter_cannot_view_applicants(self, client, auth_headers_candidate, auth_headers_recruiter):
        job_id = _post_job(client, auth_headers_recruiter)
        _apply(client, auth_headers_candidate, job_id)
        r2 = client.post("/auth/register/recruiter", json={
            "email": f"r_{uuid.uuid4().hex[:8]}@test.com",
            "password": "pw1234", "full_name": "R2",
            "company_name": f"OtherCo_{uuid.uuid4().hex[:6]}",
        })
        token2 = r2.json()["access_token"]
        res = client.get(f"/applications/job/{job_id}", headers={"Authorization": f"Bearer {token2}"})
        assert res.status_code == 403
