# Job Portak — Backend (FastAPI)

AI-powered job portal API. This repository contains **only the backend** and is
wired for CI/CD: every push runs the test suite on GitHub Actions, and a passing
build on `main` triggers a deploy to Render.

## Stack
- FastAPI + Uvicorn
- MongoDB (PyMongo)
- JWT auth, OpenAI integration, S3 uploads
- pytest + mongomock for tests (no real DB needed)

## Run locally
```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt -r requirements-dev.txt
cp .env.example .env             # fill in your values
uvicorn app.main:app --reload
```
API docs: http://localhost:8000/docs

## Run tests
```bash
pytest -q
```

## CI/CD pipeline

`.github/workflows/ci-cd.yml` defines two jobs:

1. **test** — runs on every push and PR. Installs deps and runs `pytest`.
2. **deploy** — runs only after `test` passes, on pushes to `main`. It calls a
   Render **Deploy Hook** to ship the new version.

### One-time setup

**On Render**
1. New → **Web Service**, connect this GitHub repo (or use the included
   `render.yaml` Blueprint).
2. Settings:
   - Runtime: Python 3.11
   - Build:  `pip install -r requirements.txt`
   - Start:  `uvicorn app.main:app --host 0.0.0.0 --port $PORT`
   - **Auto-Deploy: Off** (GitHub Actions controls deploys).
3. Add environment variables: `MONGO_URI`, `MONGO_DB_NAME`, `JWT_SECRET`,
   `OPENAI_API_KEY`, `OPENAI_MODEL`, `CORS_ORIGINS`.
4. Settings → **Deploy Hook** → copy the URL.

**On GitHub**
- Repo → Settings → Secrets and variables → Actions → **New repository secret**
  - Name: `RENDER_DEPLOY_HOOK_URL`
  - Value: the Render deploy hook URL.

After that, every push to `main` runs tests and (if green) deploys to Render.
