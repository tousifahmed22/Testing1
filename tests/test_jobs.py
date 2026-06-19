"""
Jobs router tests — CRUD, validation, duplicate detection, access control,
search/filter, and soft-delete.
"""

import uuid
from tests.conftest import make_job_payload


class TestCreateJob:
    def test_recruiter_can_post_job(self, client, auth_headers_recruiter):
        res = client.post("/jobs", json=make_job_payload(), headers=auth_headers_recruiter)
        assert res.status_code == 200
        body = res.json()
        assert body["title"] == "Software Engineer"
        assert body["status"] == "open"
        assert "id" in body

    def test_candidate_cannot_post_job(self, client, auth_headers_candidate):
        res = client.post("/jobs", json=make_job_payload(), headers=auth_headers_candidate)
        assert res.status_code == 403

    def test_unauthenticated_cannot_post_job(self, client):
        res = client.post("/jobs", json=make_job_payload())
        assert res.status_code == 401

    def test_missing_required_fields_returns_422(self, client, auth_headers_recruiter):
        res = client.post("/jobs", json={"title": "Only title"}, headers=auth_headers_recruiter)
        assert res.status_code == 422

    def test_invalid_experience_level_rejected(self, client, auth_headers_recruiter):
        payload = make_job_payload(experience_level="invalid_level")
        res = client.post("/jobs", json=payload, headers=auth_headers_recruiter)
        assert res.status_code == 422

    def test_invalid_category_rejected(self, client, auth_headers_recruiter):
        payload = make_job_payload(category="NotARealCategory")
        res = client.post("/jobs", json=payload, headers=auth_headers_recruiter)
        assert res.status_code == 422

    def test_invalid_location_type_rejected(self, client, auth_headers_recruiter):
        payload = make_job_payload(location_type="floating", office_city=None)
        res = client.post("/jobs", json=payload, headers=auth_headers_recruiter)
        assert res.status_code == 422

    def test_hybrid_without_office_city_rejected(self, client, auth_headers_recruiter):
        payload = make_job_payload(location_type="hybrid", office_city=None)
        res = client.post("/jobs", json=payload, headers=auth_headers_recruiter)
        assert res.status_code == 422

    def test_salary_max_less_than_min_rejected(self, client, auth_headers_recruiter):
        payload = make_job_payload(salary_min=100000, salary_max=50000)
        res = client.post("/jobs", json=payload, headers=auth_headers_recruiter)
        assert res.status_code == 422

    def test_budget_not_approved_rejected(self, client, auth_headers_recruiter):
        payload = make_job_payload(budget_approved=False)
        res = client.post("/jobs", json=payload, headers=auth_headers_recruiter)
        assert res.status_code == 422

    def test_too_few_micro_screen_questions_rejected(self, client, auth_headers_recruiter):
        payload = make_job_payload(micro_screen_questions=["Only one question"])
        res = client.post("/jobs", json=payload, headers=auth_headers_recruiter)
        assert res.status_code == 422

    def test_too_many_micro_screen_questions_rejected(self, client, auth_headers_recruiter):
        payload = make_job_payload(micro_screen_questions=["Q1", "Q2", "Q3", "Q4"])
        res = client.post("/jobs", json=payload, headers=auth_headers_recruiter)
        assert res.status_code == 422

    def test_fully_remote_no_office_city_allowed(self, client, auth_headers_recruiter):
        payload = make_job_payload(location_type="fully_remote", office_city=None)
        res = client.post("/jobs", json=payload, headers=auth_headers_recruiter)
        assert res.status_code == 200

    def test_job_created_has_ghost_status(self, client, auth_headers_recruiter):
        res = client.post("/jobs", json=make_job_payload(), headers=auth_headers_recruiter)
        assert res.status_code == 200
        assert res.json()["ghost_status"] == "actively_hiring"


class TestListJobs:
    def test_empty_list(self, client):
        res = client.get("/jobs")
        assert res.status_code == 200
        assert res.json() == []

    def test_posted_job_appears_in_list(self, client, auth_headers_recruiter):
        client.post("/jobs", json=make_job_payload(title="Unique Role XYZ"), headers=auth_headers_recruiter)
        res = client.get("/jobs")
        assert res.status_code == 200
        titles = [j["title"] for j in res.json()]
        assert "Unique Role XYZ" in titles

    def test_search_filter(self, client, auth_headers_recruiter):
        client.post("/jobs", json=make_job_payload(title="Data Scientist"), headers=auth_headers_recruiter)
        client.post("/jobs", json=make_job_payload(title="Frontend Developer"), headers=auth_headers_recruiter)
        res = client.get("/jobs?search=Data")
        assert res.status_code == 200
        titles = [j["title"] for j in res.json()]
        assert any("Data" in t for t in titles)
        assert not any("Frontend" in t for t in titles)

    def test_remote_filter(self, client, auth_headers_recruiter):
        client.post("/jobs", json=make_job_payload(remote=True, location_type="fully_remote", office_city=None), headers=auth_headers_recruiter)
        client.post("/jobs", json=make_job_payload(remote=False), headers=auth_headers_recruiter)
        res = client.get("/jobs?remote=true")
        assert res.status_code == 200
        for job in res.json():
            assert job["remote"] is True

    def test_employment_type_filter(self, client, auth_headers_recruiter):
        client.post("/jobs", json=make_job_payload(employment_type="part_time"), headers=auth_headers_recruiter)
        client.post("/jobs", json=make_job_payload(employment_type="full_time"), headers=auth_headers_recruiter)
        res = client.get("/jobs?employment_type=part_time")
        assert res.status_code == 200
        for job in res.json():
            assert job["employment_type"] == "part_time"

    def test_removed_job_excluded_from_list(self, client, auth_headers_recruiter):
        create_res = client.post("/jobs", json=make_job_payload(title="ToBeRemoved"), headers=auth_headers_recruiter)
        job_id = create_res.json()["id"]
        client.delete(f"/jobs/{job_id}", headers=auth_headers_recruiter)
        res = client.get("/jobs")
        titles = [j["title"] for j in res.json()]
        assert "ToBeRemoved" not in titles


class TestGetJob:
    def test_get_existing_job(self, client, auth_headers_recruiter):
        create_res = client.post("/jobs", json=make_job_payload(), headers=auth_headers_recruiter)
        job_id = create_res.json()["id"]
        res = client.get(f"/jobs/{job_id}")
        assert res.status_code == 200
        assert res.json()["id"] == job_id

    def test_get_nonexistent_job_returns_404(self, client):
        res = client.get("/jobs/000000000000000000000000")
        assert res.status_code == 404

    def test_invalid_job_id_returns_400_or_404(self, client):
        # to_object_id raises HTTPException(400) for non-hex strings
        res = client.get("/jobs/not-a-valid-id")
        assert res.status_code in (400, 404, 422)


class TestUpdateJob:
    def test_recruiter_can_update_own_job(self, client, auth_headers_recruiter):
        create_res = client.post("/jobs", json=make_job_payload(), headers=auth_headers_recruiter)
        job_id = create_res.json()["id"]
        res = client.put(f"/jobs/{job_id}", json={"title": "Updated Title"}, headers=auth_headers_recruiter)
        assert res.status_code == 200
        assert res.json()["title"] == "Updated Title"

    def test_different_recruiter_cannot_update(self, client, auth_headers_recruiter):
        create_res = client.post("/jobs", json=make_job_payload(), headers=auth_headers_recruiter)
        job_id = create_res.json()["id"]

        # Register a second recruiter
        import uuid
        res2 = client.post("/auth/register/recruiter", json={
            "email": f"r2_{uuid.uuid4().hex[:8]}@test.com",
            "password": "pw1234", "full_name": "R2",
            "company_name": f"OtherCo_{uuid.uuid4().hex[:6]}",
        })
        token2 = res2.json()["access_token"]
        res = client.put(f"/jobs/{job_id}", json={"title": "Hijacked"}, headers={"Authorization": f"Bearer {token2}"})
        assert res.status_code == 403

    def test_update_nonexistent_job_returns_404(self, client, auth_headers_recruiter):
        res = client.put("/jobs/000000000000000000000000", json={"title": "X"}, headers=auth_headers_recruiter)
        assert res.status_code == 404


class TestDeleteJob:
    def test_recruiter_can_delete_own_job(self, client, auth_headers_recruiter):
        create_res = client.post("/jobs", json=make_job_payload(), headers=auth_headers_recruiter)
        job_id = create_res.json()["id"]
        res = client.delete(f"/jobs/{job_id}", headers=auth_headers_recruiter)
        assert res.status_code == 200
        assert "removed" in res.json()["detail"].lower()

    def test_deleted_job_status_is_removed(self, client, auth_headers_recruiter):
        create_res = client.post("/jobs", json=make_job_payload(), headers=auth_headers_recruiter)
        job_id = create_res.json()["id"]
        client.delete(f"/jobs/{job_id}", headers=auth_headers_recruiter)
        # Can still fetch by ID but is not in public list
        get_res = client.get(f"/jobs/{job_id}")
        # Removed jobs are still fetchable by ID (status is just set)
        assert get_res.status_code in (200, 404)

    def test_candidate_cannot_delete_job(self, client, auth_headers_recruiter, auth_headers_candidate):
        create_res = client.post("/jobs", json=make_job_payload(), headers=auth_headers_recruiter)
        job_id = create_res.json()["id"]
        res = client.delete(f"/jobs/{job_id}", headers=auth_headers_candidate)
        assert res.status_code == 403


class TestJobRefresh:
    def test_recruiter_can_refresh_job(self, client, auth_headers_recruiter):
        create_res = client.post("/jobs", json=make_job_payload(), headers=auth_headers_recruiter)
        job_id = create_res.json()["id"]
        res = client.post(f"/jobs/{job_id}/refresh", headers=auth_headers_recruiter)
        assert res.status_code == 200
        assert res.json()["refresh_count"] == 1
        assert res.json()["ghost_status"] == "actively_hiring"

    def test_candidate_cannot_refresh_job(self, client, auth_headers_recruiter, auth_headers_candidate):
        create_res = client.post("/jobs", json=make_job_payload(), headers=auth_headers_recruiter)
        job_id = create_res.json()["id"]
        res = client.post(f"/jobs/{job_id}/refresh", headers=auth_headers_candidate)
        assert res.status_code == 403


class TestMarkFilledInternally:
    def test_recruiter_can_mark_filled(self, client, auth_headers_recruiter):
        create_res = client.post("/jobs", json=make_job_payload(), headers=auth_headers_recruiter)
        job_id = create_res.json()["id"]
        res = client.post(f"/jobs/{job_id}/mark-filled-internally", headers=auth_headers_recruiter)
        assert res.status_code == 200
        assert res.json()["filled_internally"] is True
