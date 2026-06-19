from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.core.config import settings
from app.core.database import init_indexes
from app.routers import (
    ai,
    applications,
    auth,
    candidates,
    chat,
    companies,
    connections,
    groups,
    interview_logs,
    interviews,
    jobs,
    messaging,
    mock_interview,
    network,
    notifications,
    offers,
    profiles,
    recruiters,
    resumes,
    reviews,
    search,
    social,
    uploads,
)

app = FastAPI(title=settings.PROJECT_NAME)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router)
app.include_router(candidates.router)
app.include_router(jobs.router)
app.include_router(applications.router)
app.include_router(resumes.router)
app.include_router(ai.router)
app.include_router(recruiters.router)
app.include_router(companies.router)
app.include_router(reviews.router)
app.include_router(messaging.router)
app.include_router(interviews.router)
app.include_router(interview_logs.router)
app.include_router(offers.router)
app.include_router(mock_interview.router)
# LinkedIn-style social features
app.include_router(connections.router)
app.include_router(social.router)
app.include_router(network.router)
app.include_router(chat.router)
app.include_router(groups.router)
app.include_router(notifications.router)
app.include_router(search.router)
app.include_router(profiles.router)
app.include_router(uploads.router)


@app.on_event("startup")
def on_startup():
    init_indexes()


@app.get("/")
def root():
    return {"status": "ok", "service": settings.PROJECT_NAME}
