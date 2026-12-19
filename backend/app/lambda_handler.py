"""
Lambda-compatible entry point for Shaadi Seating Solver.

This module provides a Lambda-compatible handler using Mangum.
It creates a minimal FastAPI app with only the health endpoint,
bypassing database initialization which is not needed for health checks.
"""

from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from mangum import Mangum

from app.core.config import settings


# Minimal lifespan that skips database initialization
@asynccontextmanager
async def lambda_lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    """
    Lambda-specific lifespan that skips database initialization.
    
    In Lambda, we don't initialize the database for health checks.
    The solver Lambda will handle its own database connections separately.
    """
    # No database initialization needed for health endpoint
    yield


def create_lambda_app() -> FastAPI:
    """Create a minimal FastAPI app for Lambda health checks."""
    
    app = FastAPI(
        title=settings.app_name,
        version="0.1.0",
        lifespan=lambda_lifespan,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )
    
    @app.get("/api/health")
    def health_check():
        """Health check endpoint for Lambda.
        
        Returns basic health status without database dependency.
        This matches the existing health endpoint contract.
        """
        return {
            "status": "healthy",
            "app": settings.app_name,
            "environment": settings.app_env,
        }
    
    return app


# Create the Lambda app and handler
lambda_app = create_lambda_app()
handler = Mangum(lambda_app, lifespan="off")


# For local testing
if __name__ == "__main__":
    import uvicorn
    uvicorn.run(lambda_app, host="0.0.0.0", port=8000)