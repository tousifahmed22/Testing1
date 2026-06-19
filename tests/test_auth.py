"""
Auth router tests — register (candidate & recruiter), login, /me, and
edge-cases (duplicate email, wrong password, bad payload).
"""

import uuid


def _email():
    return f"user_{uuid.uuid4().hex[:8]}@test.com"


class TestRegisterCandidate:
    def test_happy_path(self, client):
        res = client.post("/auth/register/candidate", json={
            "email": _email(),
            "password": "secure123",
            "full_name": "Alice Smith",
        })
        assert res.status_code == 200
        body = res.json()
        assert "access_token" in body
        assert body["role"] == "candidate"
        assert "user_id" in body

    def test_duplicate_email_rejected(self, client):
        email = _email()
        payload = {"email": email, "password": "secure123", "full_name": "Bob"}
        client.post("/auth/register/candidate", json=payload)
        res = client.post("/auth/register/candidate", json=payload)
        assert res.status_code == 400
        assert "already registered" in res.json()["detail"].lower()

    def test_missing_fields_returns_422(self, client):
        res = client.post("/auth/register/candidate", json={"email": _email()})
        assert res.status_code == 422

    def test_invalid_email_returns_422(self, client):
        res = client.post("/auth/register/candidate", json={
            "email": "not-an-email",
            "password": "secure123",
            "full_name": "Carol",
        })
        assert res.status_code == 422

    def test_short_password_rejected(self, client):
        res = client.post("/auth/register/candidate", json={
            "email": _email(),
            "password": "abc",
            "full_name": "Dave",
        })
        assert res.status_code == 422


class TestRegisterRecruiter:
    def test_happy_path(self, client):
        res = client.post("/auth/register/recruiter", json={
            "email": _email(),
            "password": "secure123",
            "full_name": "Eve Recruiter",
            "company_name": f"Corp_{uuid.uuid4().hex[:6]}",
        })
        assert res.status_code == 200
        body = res.json()
        assert body["role"] == "recruiter"
        assert "access_token" in body

    def test_creates_company_automatically(self, client):
        company_name = f"AutoCo_{uuid.uuid4().hex[:6]}"
        res = client.post("/auth/register/recruiter", json={
            "email": _email(),
            "password": "secure123",
            "full_name": "Frank",
            "company_name": company_name,
        })
        assert res.status_code == 200
        token = res.json()["access_token"]
        me = client.get("/auth/me", headers={"Authorization": f"Bearer {token}"})
        assert me.json()["company_id"] is not None

    def test_second_recruiter_same_company(self, client):
        """Two recruiters joining the same company name share one company record."""
        company_name = f"SharedCo_{uuid.uuid4().hex[:6]}"
        r1 = client.post("/auth/register/recruiter", json={
            "email": _email(), "password": "pw1234", "full_name": "G1",
            "company_name": company_name,
        })
        r2 = client.post("/auth/register/recruiter", json={
            "email": _email(), "password": "pw1234", "full_name": "G2",
            "company_name": company_name,
        })
        assert r1.status_code == 200
        assert r2.status_code == 200
        t1 = r1.json()["access_token"]
        t2 = r2.json()["access_token"]
        m1 = client.get("/auth/me", headers={"Authorization": f"Bearer {t1}"}).json()
        m2 = client.get("/auth/me", headers={"Authorization": f"Bearer {t2}"}).json()
        assert m1["company_id"] == m2["company_id"]

    def test_duplicate_email_rejected(self, client):
        email = _email()
        payload = {
            "email": email, "password": "secure123",
            "full_name": "H", "company_name": "HC",
        }
        client.post("/auth/register/recruiter", json=payload)
        res = client.post("/auth/register/recruiter", json=payload)
        assert res.status_code == 400


class TestLogin:
    def test_candidate_login(self, client):
        email = _email()
        client.post("/auth/register/candidate", json={
            "email": email, "password": "mypass123", "full_name": "Ivy",
        })
        res = client.post("/auth/login", json={"email": email, "password": "mypass123"})
        assert res.status_code == 200
        body = res.json()
        assert "access_token" in body
        assert body["role"] == "candidate"

    def test_wrong_password(self, client):
        email = _email()
        client.post("/auth/register/candidate", json={
            "email": email, "password": "correct123", "full_name": "Jake",
        })
        res = client.post("/auth/login", json={"email": email, "password": "wrong"})
        assert res.status_code == 401

    def test_unknown_email(self, client):
        res = client.post("/auth/login", json={
            "email": "nobody@nowhere.com", "password": "anything",
        })
        assert res.status_code == 401

    def test_missing_credentials_returns_422(self, client):
        res = client.post("/auth/login", json={})
        assert res.status_code == 422


class TestGetMe:
    def test_returns_user_profile(self, client, candidate_token):
        token, user_id, email = candidate_token
        res = client.get("/auth/me", headers={"Authorization": f"Bearer {token}"})
        assert res.status_code == 200
        body = res.json()
        assert body["id"] == user_id
        assert body["email"] == email
        assert body["role"] == "candidate"

    def test_no_token_returns_401(self, client):
        res = client.get("/auth/me")
        assert res.status_code == 401

    def test_invalid_token_returns_401(self, client):
        res = client.get("/auth/me", headers={"Authorization": "Bearer bad.token.here"})
        assert res.status_code == 401

    def test_recruiter_me_has_company_id(self, client, recruiter_token):
        token, _, company_id, _ = recruiter_token
        res = client.get("/auth/me", headers={"Authorization": f"Bearer {token}"})
        assert res.status_code == 200
        assert res.json()["company_id"] == company_id
        assert res.json()["role"] == "recruiter"
