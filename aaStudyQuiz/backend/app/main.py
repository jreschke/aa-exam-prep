import logging

from fastapi import Depends, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.auth import get_current_user_id, is_admin
from app.config import settings

logger = logging.getLogger(__name__)

app = FastAPI(
    title="AA Exam Prep API",
    description="AI-generated, source-cited MCQ quiz backend for Anesthesia Assistant certification prep",
    version="0.1.0",
)


# Registered before CORS on purpose, so CORS wraps it. A crash otherwise reaches the
# browser without CORS headers, and the browser hides the reply and says only
# "Load failed" or "Failed to fetch".
@app.middleware("http")
async def unhandled_errors_as_json(request: Request, call_next):
    try:
        return await call_next(request)
    except Exception:
        logger.exception("unhandled error on %s %s", request.method, request.url.path)
        return JSONResponse(status_code=500, content={"detail": "Internal server error"})


app.add_middleware(
    CORSMiddleware,
    allow_origins=[origin.strip() for origin in settings.frontend_origins.split(",") if origin.strip()],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health")
async def health() -> dict:
    return {"status": "ok"}


@app.get("/me")
async def me(user_id: str = Depends(get_current_user_id)) -> dict:
    """Lets the frontend decide whether to show admin pages. The server still checks every admin call."""
    return {"user_id": user_id, "is_admin": is_admin(user_id)}


# Routers are registered here as each module lands (T028, T037, T042, T045, T053, ...)
from app.admin.reviews import router as review_router
from app.admin.routes import router as admin_router
from app.disputes.routes import router as disputes_router
from app.evaluation.routes import router as evaluation_router
from app.ingestion.routes import router as ingestion_router
from app.mastery.routes import router as mastery_router
from app.presentations import router as presentation_router
from app.quiz.routes import router as quiz_router
from app.quiz_attempts.routes import router as quiz_attempts_router
from app.taxonomy.routes import router as taxonomy_router

app.include_router(ingestion_router)
app.include_router(taxonomy_router)
app.include_router(quiz_router)
app.include_router(disputes_router)
app.include_router(mastery_router)
app.include_router(evaluation_router)
app.include_router(quiz_attempts_router)
app.include_router(admin_router)
app.include_router(presentation_router)


app.include_router(review_router)
