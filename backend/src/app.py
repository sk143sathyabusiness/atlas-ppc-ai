"""FastAPI application for ATLAS PPC AI."""

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from . import settings
from .routers import (
    analytics,
    assistant,
    cache_admin,
    cloud_upload,
    contacts,
    factory_plan,
    health,
    merchandiser,
    meta,
    modules,
    orders,
    portal,
    profile,
    queries,
    staff,
    tickets,
    tna,
    uploads,
    workflow,
)
from .supabase import SupabaseError


def create_app() -> FastAPI:
    app = FastAPI(
        title="ATLAS PPC AI API",
        version="1.0.0",
        description=(
            "PPC analytics for the garment factory: order status, yarn/fabric "
            "stage progress, cut-to-pack and TNA workspace."
        ),
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.CORS_ORIGINS,
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    for router in (
        health.router,
        profile.router,
        staff.router,
        cache_admin.router,
        meta.router,
        analytics.router,
        orders.router,
        tna.router,
        modules.router,
        uploads.router,
        assistant.router,
        contacts.router,
        factory_plan.router,
        # The portal session routes must be matched before /portal/{token}.
        portal.router,
        merchandiser.router,
        queries.router,
        tickets.router,
        workflow.router,
        cloud_upload.router,
    ):
        app.include_router(router, prefix="/api")

    @app.get("/")
    def root() -> dict:
        return {
            "service": "atlas-ppc-ai-api",
            "docs": "/docs",
            "health": "/api/health",
        }

    @app.exception_handler(SupabaseError)
    async def supabase_error_handler(_request, error: SupabaseError) -> JSONResponse:
        return JSONResponse(status_code=503, content={"detail": str(error)})

    return app


app = create_app()
