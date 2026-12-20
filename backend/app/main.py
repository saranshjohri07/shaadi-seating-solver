from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api import constraints, events, guests, seating, venue
from app.core.config import settings
from app.core.database import SessionLocal, init_db
from app.core.exceptions import DomainError
from app.services import seating_service


@asynccontextmanager
async def lifespan(app: FastAPI):
    if settings.persistence_backend == "sqlite":
        init_db()
        with SessionLocal() as db:
            seating_service.recover_interrupted_jobs(db)
    yield


app = FastAPI(title=settings.app_name, version="0.1.0", lifespan=lifespan)


app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        origin.strip() for origin in settings.cors_origins.split(",") if origin.strip()
    ],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(DomainError)
async def domain_error_handler(request: Request, exc: DomainError):
    return JSONResponse(status_code=exc.status_code, content={"detail": exc.message})


app.include_router(events.router)
app.include_router(guests.router)
app.include_router(venue.router)

app.include_router(constraints.router)
app.include_router(seating.router)


@app.get("/api/health")
def health_check():
    return {
        "status": "healthy",
        "app": settings.app_name,
        "environment": settings.app_env,
    }
