"""FastAPI application for ATLAS PPC AI."""

import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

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
    ui,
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
        ui.router,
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

    # Unhandled errors (e.g. a Worker 1102 mid-mail) must still return JSON
    # through CORS, or the browser reports a bare CORS/no-header failure and
    # the user cannot tell a server error from a blocked request.
    @app.exception_handler(Exception)
    async def unhandled_error_handler(request: Request, error: Exception) -> JSONResponse:
        logging.getLogger(__name__).exception(
            "Unhandled error on %s %s", request.method, request.url.path
        )
        return JSONResponse(
            status_code=500,
            content={"detail": "The server hit an error. Please try again."},
        )

    @app.exception_handler(StarletteHTTPException)
    async def http_error_handler(_request: Request, error: StarletteHTTPException) -> JSONResponse:
        return JSONResponse(status_code=error.status_code, content={"detail": str(error.detail)})

    @app.exception_handler(RequestValidationError)
    async def validation_error_handler(_request: Request, error: RequestValidationError) -> JSONResponse:
        messages = "; ".join(
            f"{'.'.join(str(part) for part in err.get('loc', ()))}: {err.get('msg', 'invalid')}"
            for err in error.errors()
        )
        return JSONResponse(status_code=422, content={"detail": messages or "Invalid request."})

    return app


app = create_app()
