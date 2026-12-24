import logging
import os
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.openapi.docs import get_swagger_ui_html, get_swagger_ui_oauth2_redirect_html
from fastapi.responses import JSONResponse

from app.api.v2.endpoints import aeroplane as aeroplane_v2
from app.api.v2.endpoints import canon
from app.api.v2.endpoints import components
from app.api.v2.endpoints import component_types
from app.api.v2.endpoints import versioning as versioning_v2
from app.api.v2.endpoints.aeroplane import component_tree
from app.api.v2.endpoints.aeroplane import construction_parts
from app.api.v2.endpoints import aeroplane_construction_plans
from app.api.v2.endpoints import construction_plans
from app.api.v2.endpoints import construction_templates
from app.api.v2.endpoints import endurance
from app.api.v2.endpoints import flight_profiles
from app.api.v2.endpoints import fuselage_slice
from app.api.v2.endpoints import health
from app.api.v2.endpoints import openvsp_import
from app.core.platform import aerosandbox_available, cad_available

# Heavy routers that transitively import CadQuery / Aerosandbox are loaded
# behind capability probes. On platforms where those libraries are excluded
# (linux/aarch64 per pyproject.toml markers) the affected routers are not
# registered; the service still starts and /health still answers.
_cad_router = None
_aeroanalysis_router = None
_operating_points_router = None
_airfoils_router = None
_section_aoa_router = None

if cad_available():
    try:
        from app.api.v2.endpoints import cad as _cad_module

        _cad_router = _cad_module.router
    except ImportError as exc:
        logging.getLogger(__name__).warning("cad router unavailable: %s", exc)

if aerosandbox_available():
    try:
        from app.api.v2.endpoints import aeroanalysis as _aeroanalysis_module

        _aeroanalysis_router = _aeroanalysis_module.router
    except ImportError as exc:
        logging.getLogger(__name__).warning("aeroanalysis router unavailable: %s", exc)

    try:
        from app.api.v2.endpoints import operating_points as _operating_points_module

        _operating_points_router = _operating_points_module.router
    except ImportError as exc:
        logging.getLogger(__name__).warning("operating_points router unavailable: %s", exc)

    try:
        from app.api.v2.endpoints import airfoils as _airfoils_module

        _airfoils_router = _airfoils_module.router
    except ImportError as exc:
        logging.getLogger(__name__).warning("airfoils router unavailable: %s", exc)

    try:
        from app.api.v2.endpoints import section_aoa as _section_aoa_module

        _section_aoa_router = _section_aoa_module.router
    except ImportError as exc:
        logging.getLogger(__name__).warning("section_aoa router unavailable: %s", exc)
from app.mcp_agent_server import create_agent_mcp_http_app
from app.mcp_server import create_mcp_http_app
from app.core.exceptions import (
    ServiceException,
    NotFoundError,
    ValidationError,
    ValidationDomainError,
    ConflictError,
    InternalError,
)
from sqlalchemy.exc import IntegrityError
from app.logging_config import setup_logging
import app.models.avl_geometry_events  # noqa: F401 — registers event listeners at startup
import app.models.stability_events  # noqa: F401 — registers event listeners at startup

from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles


setup_logging()


def create_app() -> FastAPI:
    mcp_app = create_mcp_http_app(path="/")
    agent_mcp_app = create_agent_mcp_http_app(path="/")

    # Compose the FastAPI lifespan from the MCP app's own lifespan and
    # a guaranteed teardown of the CAD ProcessPoolExecutor so that
    # worker processes do not outlive the server (or test run).
    @asynccontextmanager
    async def _combined_lifespan(app: "FastAPI"):
        from app.services import cad_service as _cad_service
        from app.services.component_type_service import seed_default_types
        from app.services.mission_objective_service import seed_mission_presets
        from app.db.session import SessionLocal

        # Idempotent safety net (gh#83): ensure the 9 default component types
        # exist. Doesn't touch user-added types — only inserts rows whose
        # `name` isn't already present. Recovers from cases where the
        # component_types table was accidentally emptied.
        try:
            _seed_session = SessionLocal()
            try:
                seed_default_types(_seed_session)
                _seed_session.commit()
            finally:
                _seed_session.close()
        except Exception as exc:  # noqa: BLE001 — never block startup on this
            logging.getLogger(__name__).warning(
                "seed_default_types at startup failed: %s",
                exc,
            )

        # Idempotent safety net (gh-546): ensure the six default Mission
        # Presets exist. Production runs Alembic which already seeds them
        # via bulk_insert, but a fresh DB built with Base.metadata.create_all
        # (e.g. dev container without migrations) would have an empty
        # mission_presets table and GET /mission-presets would return [].
        try:
            _seed_session = SessionLocal()
            try:
                seed_mission_presets(_seed_session)
                _seed_session.commit()
            finally:
                _seed_session.close()
        except Exception as exc:  # noqa: BLE001 — never block startup on this
            logging.getLogger(__name__).warning(
                "seed_mission_presets at startup failed: %s",
                exc,
            )

        from app.services.invalidation_service import register_handlers

        register_handlers()

        from app.services.retrim_service import retrim_dirty_ops
        from app.core.background_jobs import job_tracker

        import asyncio as _asyncio

        # Bind the FastAPI event loop so JobTracker can schedule from
        # worker threads (asyncio.to_thread inside the recompute
        # pipeline).
        job_tracker.bind_loop(_asyncio.get_running_loop())
        job_tracker.set_trim_function(retrim_dirty_ops)

        from app.db.session import SessionLocal as _SessionLocal
        from app.models.aeroplanemodel import AeroplaneModel as _AeroplaneModel
        from app.services.assumption_compute_service import (
            recompute_assumptions as _recompute_assumptions,
        )

        def _recompute_sync(aeroplane_id: int) -> None:
            db = _SessionLocal()
            try:
                aeroplane = (
                    db.query(_AeroplaneModel).filter(_AeroplaneModel.id == aeroplane_id).first()
                )
                if aeroplane is None:
                    return
                _recompute_assumptions(db, str(aeroplane.uuid))
                db.commit()
            except Exception:
                db.rollback()
                raise
            finally:
                db.close()

        async def _recompute_wrapper(aeroplane_id: int) -> None:
            # ASB calls are CPU-bound (~200 calls per recompute). Running them
            # directly on the event loop would block all other requests.
            await _asyncio.to_thread(_recompute_sync, aeroplane_id)

        job_tracker.set_recompute_function(_recompute_wrapper)

        async with mcp_app.lifespan(app), agent_mcp_app.lifespan(app):
            try:
                yield
            finally:
                from app.core.background_jobs import job_tracker

                await job_tracker.shutdown()
                _cad_service.shutdown_executor()
                from app.services import operating_point_generator_service as _opg

                _opg.shutdown_opg_executor()
                from app.services import canon_service as _canon_service

                await _canon_service.close_kernel()

    app = FastAPI(
        title="da3dalus Model Context Protocol (v2)",
        version="2.0.0",
        openapi_url="/openapi.json",  # served at /api/v2/openapi.json
        docs_url=None,  # custom route below with custom favicon
        redoc_url="/redoc",  # served at /api/v2/redoc
        lifespan=_combined_lifespan,
    )
    app.include_router(health.router, prefix="", tags=["health"])
    app.include_router(endurance.router, prefix="", tags=["endurance"])
    app.include_router(canon.router, prefix="", tags=["canon"])
    # Versioning router BEFORE the aeroplane base router so the static route
    # /aeroplanes/compare is matched ahead of /aeroplanes/{aeroplane_id} (gh-914).
    app.include_router(versioning_v2.router, prefix="", tags=["versioning"])
    app.include_router(aeroplane_v2.router, prefix="", tags=[])
    app.include_router(openvsp_import.router, prefix="/api/v2", tags=["import"])
    app.include_router(components.router, prefix="", tags=["components"])
    app.include_router(component_types.router, prefix="", tags=["component-types"])
    app.include_router(component_tree.router, prefix="", tags=["component-tree"])
    app.include_router(construction_parts.router, prefix="", tags=["construction-parts"])
    app.include_router(aeroplane_construction_plans.router, prefix="", tags=["construction-plans"])
    app.include_router(construction_plans.router, prefix="", tags=["construction-plans"])
    app.include_router(construction_templates.router, prefix="", tags=["construction-templates"])
    app.include_router(flight_profiles.router, prefix="", tags=["flight-profiles"])
    app.include_router(fuselage_slice.router, prefix="", tags=["fuselages"])
    if _cad_router is not None:
        app.include_router(_cad_router, prefix="", tags=["cad"])
    if _aeroanalysis_router is not None:
        app.include_router(_aeroanalysis_router, prefix="", tags=[])
    if _operating_points_router is not None:
        app.include_router(_operating_points_router, prefix="", tags=["operating_points"])
    if _airfoils_router is not None:
        app.include_router(_airfoils_router, prefix="", tags=["airfoils"])
    if _section_aoa_router is not None:
        app.include_router(_section_aoa_router, prefix="", tags=["wings"])

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],  # copied from other python backends to resolve the cors origin problem
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # Ensure tmp directory exists
    os.makedirs("tmp", exist_ok=True)

    # Mount static files
    app.mount("/static", StaticFiles(directory="tmp"), name="static")
    app.mount("/assets", StaticFiles(directory="app/static"), name="assets")
    app.mount("/mcp", mcp_app)
    app.mount("/mcp-agent", agent_mcp_app)

    @app.get("/docs", include_in_schema=False)
    async def custom_swagger_ui_html():
        return get_swagger_ui_html(
            openapi_url=app.openapi_url,
            title=f"{app.title} - Swagger UI",
            swagger_favicon_url="/assets/swagger-favicon.svg",
            oauth2_redirect_url=app.swagger_ui_oauth2_redirect_url,
            swagger_ui_parameters=app.swagger_ui_parameters,
        )

    @app.get(app.swagger_ui_oauth2_redirect_url, include_in_schema=False)
    async def swagger_ui_redirect():
        return get_swagger_ui_oauth2_redirect_html()

    return app


app = create_app()


def _safe_json(value):
    return jsonable_encoder(value, custom_encoder={BaseException: lambda e: str(e)})


# Global exception handler for ServiceException hierarchy
@app.exception_handler(ServiceException)
async def service_exception_handler(request: Request, exc: ServiceException):
    """Translate service exceptions to HTTP responses."""
    if isinstance(exc, NotFoundError):
        status_code = 404
        error_code = "not_found"
        logging.getLogger(__name__).info("4xx NotFound: %s", exc.details)
    elif isinstance(exc, (ValidationError, ValidationDomainError)):
        status_code = 422
        error_code = "validation_error"
        logging.getLogger(__name__).info("4xx Validation: %s", exc.details)
    elif isinstance(exc, ConflictError):
        status_code = 409
        error_code = "conflict"
        logging.getLogger(__name__).info("4xx Conflict: %s", exc.details)
    elif isinstance(exc, InternalError):
        status_code = 500
        error_code = "internal_error"
        logging.getLogger(__name__).exception("5xx InternalError")
    else:
        status_code = 500
        error_code = "service_error"
        logging.getLogger(__name__).exception("5xx ServiceException")

    return JSONResponse(
        status_code=status_code,
        content={
            "error": {
                "code": error_code,
                "message": exc.message,
                "details": _safe_json(exc.details) if exc.details else None,
            }
        },
    )


@app.exception_handler(IntegrityError)
async def integrity_error_handler(request: Request, exc: IntegrityError):
    return JSONResponse(
        status_code=409,
        content={
            "error": {
                "code": "conflict",
                "message": "name existiert bereits",
                "details": None,
            }
        },
    )


@app.exception_handler(RequestValidationError)
async def request_validation_exception_handler(request: Request, exc: RequestValidationError):
    details = _safe_json(exc.errors())
    return JSONResponse(
        status_code=422,
        content={
            "error": {
                "code": "validation_error",
                "message": "Ungültige Eingabedaten",
                "details": details,
            }
        },
    )


@app.exception_handler(Exception)
async def unexpected_exception_handler(request: Request, exc: Exception):
    """Answer any otherwise unhandled exception with the one error envelope (ADR 0019).

    The exception text, paths and stack trace stay in the server log.
    """
    logging.getLogger(__name__).error(
        "5xx unhandled exception on %s %s",
        request.method,
        request.url.path,
        exc_info=(type(exc), exc, exc.__traceback__),
    )
    return JSONResponse(
        status_code=500,
        content={
            "error": {
                "code": "internal_error",
                "message": "Internal server error",
                "details": None,
            }
        },
    )


import uvicorn


def run_app(entry_point: str = "app.main:app", port: int = 8000) -> None:
    from app.core.config import settings as app_settings

    uvicorn.run(entry_point, host=app_settings.UVICORN_HOST, port=port, reload=True)


if __name__ == "__main__":
    run_app()
