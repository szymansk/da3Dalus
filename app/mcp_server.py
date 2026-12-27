"""Native FastMCP tool server for the da3Dalus CAD modelling service."""

import base64
import inspect
import json
import mimetypes
import shutil
from dataclasses import dataclass
from pathlib import Path
from threading import Lock
from typing import Any, Callable
from urllib.parse import urlparse
from uuid import uuid4

from fastapi.encoders import jsonable_encoder
from fastapi.responses import FileResponse, JSONResponse, Response
from fastmcp import Context, FastMCP
from fastmcp.exceptions import NotFoundError
from fastmcp.resources import ResourceContent, ResourceResult
from fastmcp.server.dependencies import get_http_request
from pydantic import UUID4

from app import schemas
from app.api.v2.endpoints import aeroanalysis
from app.api.v2.endpoints import airfoils
from app.api.v2.endpoints import cad
from app.api.v2.endpoints import flight_profiles
from app.api.v2.endpoints import operating_points
from app.api.v2.endpoints.aeroplane import base as aeroplane_base
from app.api.v2.endpoints.aeroplane import design_assumptions
from app.api.v2.endpoints.aeroplane import fuselages as aeroplane_fuselages
from app.api.v2.endpoints.aeroplane import wings as aeroplane_wings
from app.db.session import SessionLocal
from app.schemas.AeroplaneRequest import (
    AeroplaneMassRequest,
    AeroplaneSettings,
    AlphaSweepRequest,
    AnalysisToolUrlType,
    CreatorUrlType,
    ExporterUrlType,
    SimpleSweepRequest,
)
from app.schemas.aeroanalysisschema import (
    AVLTrimRequest,
    GenerateOperatingPointSetRequest,
    OperatingPointSchema,
    OperatingPointSetSchema,
    StoredOperatingPointCreate,
    TrimOperatingPointRequest,
)
from app.schemas.design_assumption import AssumptionSourceSwitch, AssumptionWrite
from app.schemas.flight_profile import (
    FlightProfileType,
    RCFlightProfileCreate,
    RCFlightProfileUpdate,
)
from app.settings import get_settings

# --- Shared literal constants (S1192) ---
_MIME_IMAGE_PNG = "image/png"
_STATIC_PREFIX = "/static/"


@dataclass(frozen=True)
class MCPToolSpec:
    name: str
    description: str
    handler: Callable[..., Any]


@dataclass(frozen=True)
class AssetEntry:
    asset_id: str
    kind: str
    file_path: Path
    mime_type: str
    public_url: str
    filename: str | None


TOOL_SPECS: list[MCPToolSpec] = []
ASSET_REGISTRY: dict[str, AssetEntry] = {}
ASSET_REGISTRY_LOCK = Lock()


def mcp_tool(name: str, description: str) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
    """Register metadata for a native FastMCP tool function."""

    def decorator(fn: Callable[..., Any]) -> Callable[..., Any]:
        TOOL_SPECS.append(MCPToolSpec(name=name, description=description, handler=fn))
        return fn

    return decorator


async def _call_endpoint(endpoint_fn: Callable[..., Any], **kwargs: Any) -> Any:
    """Call a FastAPI endpoint function with a managed database session."""
    with SessionLocal() as db:
        endpoint_parameters = inspect.signature(endpoint_fn).parameters
        call_kwargs = dict(kwargs)
        if "db" in endpoint_parameters:
            call_kwargs["db"] = db

        result = endpoint_fn(**call_kwargs)
        if inspect.isawaitable(result):
            result = await result
        return _normalize_result(result)


def _normalize_result(result: Any) -> Any:
    """Convert FastAPI-specific return types into MCP-friendly JSON values."""
    if result is None:
        return {"status": "ok"}

    if isinstance(result, JSONResponse):
        if not result.body:
            return {"status_code": result.status_code}
        return json.loads(result.body.decode("utf-8"))

    if isinstance(result, FileResponse):
        return {
            "file_path": str(result.path),
            "filename": result.filename,
            "media_type": result.media_type,
        }

    if isinstance(result, Response):
        if result.media_type and result.media_type.startswith("image/"):
            return {
                "media_type": result.media_type,
                "encoding": "base64",
                "data": base64.b64encode(result.body).decode("ascii"),
            }

        if result.body:
            if result.media_type == "application/json":
                return json.loads(result.body.decode("utf-8"))
            return {
                "media_type": result.media_type,
                "content": result.body.decode("utf-8", errors="replace"),
            }

        return {"status_code": result.status_code}

    return jsonable_encoder(result)


def _normalize_file_path(file_path: str | Path) -> Path:
    path = Path(file_path)
    if not path.is_absolute():
        path = Path.cwd() / path
    return path.resolve()


def _base_url_from_request_url(request_url: str) -> str | None:
    parsed = urlparse(request_url)
    if not parsed.scheme or not parsed.netloc:
        return None

    path_prefix = parsed.path.rstrip("/")
    if path_prefix.endswith("/mcp"):
        path_prefix = path_prefix[: -len("/mcp")]

    return f"{parsed.scheme}://{parsed.netloc}{path_prefix}".rstrip("/")


def _base_url_from_context(ctx: Context | None) -> str | None:
    """Derive a public base URL from the active MCP request context when available."""
    if ctx is None:
        return None

    request_context = getattr(ctx, "request_context", None)
    request = getattr(request_context, "request", None)
    request_url = getattr(request, "url", None)
    if request_url is None:
        return None

    return _base_url_from_request_url(str(request_url))


def _base_url_from_active_request() -> str | None:
    """Derive a public base URL from the active MCP HTTP request when available."""
    try:
        request = get_http_request()
    except RuntimeError:
        return None

    return _base_url_from_request_url(str(request.url))


def resolve_public_base_url(ctx: Context | None = None) -> str:
    """Resolve the public base URL for static assets."""
    request_base_url = _base_url_from_context(ctx) or _base_url_from_active_request()
    if request_base_url:
        return request_base_url
    return get_settings().base_url.rstrip("/")


def build_public_url_from_tmp_path(file_path: Path, *, base_url: str | None = None) -> str:
    """Build a public /static URL from a file located under tmp/."""
    normalized = _normalize_file_path(file_path)
    tmp_root = _normalize_file_path("tmp")
    relative_path = normalized.relative_to(tmp_root)
    resolved_base_url = (base_url or get_settings().base_url).rstrip("/")
    return f"{resolved_base_url}{_STATIC_PREFIX}{relative_path.as_posix()}"


def _resolve_tmp_path_from_static_url(url: str) -> Path:
    parsed = urlparse(url)
    path = parsed.path if parsed.scheme else url
    if path.startswith(_STATIC_PREFIX):
        return _normalize_file_path(Path("tmp") / path.removeprefix(_STATIC_PREFIX))
    raise ValueError(f"Unsupported static URL format: {url}")


def resolve_tmp_path_from_known_output(payload: Any) -> Path:
    """Resolve a local tmp file path from URL/file endpoint outputs."""
    if isinstance(payload, dict) and payload.get("file_path"):
        return _normalize_file_path(payload["file_path"])

    candidate: str | None = None
    if isinstance(payload, str):
        candidate = payload
    elif isinstance(payload, dict) and isinstance(payload.get("url"), str):
        candidate = payload["url"]

    if not candidate:
        raise ValueError(f"Unable to resolve file path from payload: {payload!r}")

    candidate_path = Path(candidate)
    if candidate_path.exists():
        return _normalize_file_path(candidate_path)

    if candidate.startswith(_STATIC_PREFIX) or _STATIC_PREFIX in candidate:
        return _resolve_tmp_path_from_static_url(candidate)

    if candidate.startswith("tmp/") or candidate.startswith("./tmp/"):
        return _normalize_file_path(candidate)

    parsed = urlparse(candidate)
    if parsed.scheme in {"http", "https"}:
        return _resolve_tmp_path_from_static_url(candidate)

    raise ValueError(f"Unsupported output payload for file resolution: {payload!r}")


def _infer_asset_kind(mime_type: str, explicit_kind: str | None = None) -> str:
    if explicit_kind:
        return explicit_kind
    return "img" if mime_type.startswith("image/") else "data"


def _store_asset_entry(
    *,
    asset_id: str,
    file_path: Path,
    mime_type: str,
    kind: str,
    filename: str | None,
    base_url: str | None = None,
) -> AssetEntry:
    public_url = build_public_url_from_tmp_path(file_path, base_url=base_url)
    entry = AssetEntry(
        asset_id=asset_id,
        kind=kind,
        file_path=file_path,
        mime_type=mime_type,
        public_url=public_url,
        filename=filename,
    )
    with ASSET_REGISTRY_LOCK:
        ASSET_REGISTRY[asset_id] = entry
    return entry


def register_file_asset(
    file_path: str | Path,
    *,
    mime_type: str | None = None,
    kind: str | None = None,
    filename: str | None = None,
    base_url: str | None = None,
) -> AssetEntry:
    """Register an existing file as MCP resource and public URL asset."""
    source_path = _normalize_file_path(file_path)
    if not source_path.exists():
        raise FileNotFoundError(f"Asset file does not exist: {source_path}")

    tmp_root = _normalize_file_path("tmp")
    normalized_path = source_path
    if tmp_root not in source_path.parents and source_path != tmp_root:
        copied_dir = tmp_root / "mcp_assets" / "external"
        copied_dir.mkdir(parents=True, exist_ok=True)
        copied_name = f"{uuid4().hex}_{source_path.name}"
        normalized_path = (copied_dir / copied_name).resolve()
        shutil.copy2(source_path, normalized_path)

    resolved_mime = (
        mime_type or mimetypes.guess_type(normalized_path.name)[0] or "application/octet-stream"
    )
    asset_kind = _infer_asset_kind(resolved_mime, explicit_kind=kind)
    asset_filename = filename or normalized_path.name

    return _store_asset_entry(
        asset_id=uuid4().hex,
        file_path=normalized_path,
        mime_type=resolved_mime,
        kind=asset_kind,
        filename=asset_filename,
        base_url=base_url,
    )


def register_bytes_asset(
    content: bytes,
    *,
    mime_type: str,
    kind: str | None = None,
    filename: str | None = None,
    base_url: str | None = None,
) -> AssetEntry:
    """Persist bytes under tmp/ and register them as MCP resource asset."""
    asset_id = uuid4().hex
    asset_kind = _infer_asset_kind(mime_type, explicit_kind=kind)

    if filename:
        target_name = filename
    else:
        default_suffix = ".png" if mime_type == _MIME_IMAGE_PNG else ".bin"
        target_name = f"{asset_id}{default_suffix}"

    target_dir = _normalize_file_path(Path("tmp") / "mcp_assets" / asset_kind / asset_id[:2])
    target_dir.mkdir(parents=True, exist_ok=True)
    target_path = (target_dir / target_name).resolve()
    target_path.write_bytes(content)

    return _store_asset_entry(
        asset_id=asset_id,
        file_path=target_path,
        mime_type=mime_type,
        kind=asset_kind,
        filename=target_name,
        base_url=base_url,
    )


def _asset_payload(entry: AssetEntry) -> dict[str, Any]:
    host_public_url = build_public_url_from_tmp_path(
        entry.file_path,
        base_url=get_settings().base_url.rstrip("/"),
    )
    payload: dict[str, Any] = {
        "resource_uri": f"{entry.kind}://{entry.asset_id}",
        # URL as seen from the MCP caller/container network.
        "url_from_docker_container": entry.public_url,
        # URL that points to the host system base URL (for browser/WebUI usage).
        "url_for_webui": host_public_url,
        # Backward-compatible alias.
        "url": host_public_url,
        "mime_type": entry.mime_type,
    }
    if entry.filename:
        payload["filename"] = entry.filename
    return payload


def _asset_entry_or_raise(asset_id: str, expected_kind: str) -> AssetEntry:
    with ASSET_REGISTRY_LOCK:
        entry = ASSET_REGISTRY.get(asset_id)

    if entry is None:
        raise NotFoundError(f"Unknown asset resource ID: {asset_id}")
    if entry.kind != expected_kind:
        raise NotFoundError(
            f"Asset {asset_id} is registered as '{entry.kind}' and cannot be read as '{expected_kind}'."
        )
    if not entry.file_path.exists():
        raise NotFoundError(f"Asset file is missing: {entry.file_path}")

    return entry


def _to_resource_result(entry: AssetEntry) -> ResourceResult:
    if entry.mime_type.startswith("text/"):
        try:
            text_content = entry.file_path.read_text(encoding="utf-8")
            return ResourceResult([ResourceContent(text_content, mime_type=entry.mime_type)])
        except UnicodeDecodeError:
            pass

    binary_content = entry.file_path.read_bytes()
    return ResourceResult([ResourceContent(binary_content, mime_type=entry.mime_type)])


def read_image_asset(asset_id: str) -> ResourceResult:
    entry = _asset_entry_or_raise(asset_id, expected_kind="img")
    return _to_resource_result(entry)


def read_data_asset(asset_id: str) -> ResourceResult:
    entry = _asset_entry_or_raise(asset_id, expected_kind="data")
    return _to_resource_result(entry)


def _register_image_payload(
    payload: Any,
    *,
    filename_prefix: str,
    base_url: str | None = None,
) -> dict[str, Any]:
    if not isinstance(payload, dict):
        raise ValueError(f"Expected image payload dict, got: {type(payload).__name__}")

    if payload.get("encoding") != "base64" or "data" not in payload:
        raise ValueError(f"Expected base64 image payload, got: {payload!r}")

    mime_type = payload.get("media_type", _MIME_IMAGE_PNG)
    suffix = ".png" if mime_type == _MIME_IMAGE_PNG else ".bin"
    filename = f"{filename_prefix}_{uuid4().hex}{suffix}"
    image_bytes = base64.b64decode(payload["data"])

    entry = register_bytes_asset(
        image_bytes,
        mime_type=mime_type,
        kind="img",
        filename=filename,
        base_url=base_url,
    )
    return _asset_payload(entry)


# Aeroplane base tools
@mcp_tool(
    name="get_all_aeroplanes",
    description="List all aeroplanes with IDs and timestamps, sorted alphabetically by name.",
)
async def get_all_aeroplanes_tool() -> Any:
    return await _call_endpoint(aeroplane_base.get_aeroplanes)


@mcp_tool(
    name="create_aeroplane",
    description="Create a new aeroplane by name and return its UUID.",
)
async def create_aeroplane_tool(name: str) -> Any:
    return await _call_endpoint(aeroplane_base.create_aeroplane, name=name)


@mcp_tool(
    name="get_aeroplane_by_id",
    description="Get the full aeroplane definition for a specific aeroplane UUID.",
)
async def get_aeroplane_by_id_tool(aeroplane_id: UUID4) -> Any:
    return await _call_endpoint(aeroplane_base.get_aeroplane, aeroplane_id=aeroplane_id)


@mcp_tool(
    name="delete_aeroplane",
    description="Delete an aeroplane and all associated data by aeroplane UUID.",
)
async def delete_aeroplane_tool(aeroplane_id: UUID4) -> Any:
    return await _call_endpoint(aeroplane_base.delete_aeroplane, aeroplane_id=aeroplane_id)


@mcp_tool(
    name="get_aeroplane_total_mass",
    description="Get the stored total mass for an aeroplane in kilograms.",
)
async def get_aeroplane_total_mass_tool(aeroplane_id: UUID4) -> Any:
    return await _call_endpoint(
        aeroplane_base.get_aeroplane_total_mass_in_kg, aeroplane_id=aeroplane_id
    )


@mcp_tool(
    name="set_aeroplane_total_mass",
    description="Create or overwrite the total aeroplane mass in kilograms.",
)
async def set_aeroplane_total_mass_tool(
    aeroplane_id: UUID4, total_mass_kg: AeroplaneMassRequest
) -> Any:
    return await _call_endpoint(
        aeroplane_base.create_aeroplane_total_mass_kg,
        aeroplane_id=aeroplane_id,
        total_mass_kg=total_mass_kg,
    )


# Airfoil tools
@mcp_tool(
    name="is_airfoil_known",
    description=(
        "Check whether an airfoil is in the airfoil table. Returns airfoil_name, known, "
        "content_hash and release_state (in_work or closed)."
    ),
)
async def is_airfoil_known_tool(airfoil_name: str) -> Any:
    return await _call_endpoint(airfoils.is_airfoil_known, airfoil_name=airfoil_name)


@mcp_tool(
    name="upload_airfoil_datfile",
    description=(
        "Upload a DAT airfoil definition. It is stored in the airfoil table in work (changeable); "
        "pass closed=true for a standard or plan-read contour that must not change. The same "
        "name with the same contour is a no-op; another contour replaces an airfoil in work only "
        "with overwrite=true and is refused for a closed airfoil."
    ),
)
async def upload_airfoil_datfile_tool(
    file_name: str, dat_content: str, overwrite: bool = False, closed: bool = False
) -> Any:
    return await _call_endpoint(
        airfoils.upload_airfoil_dat_content,
        file_name=file_name,
        dat_content=dat_content,
        overwrite=overwrite,
        closed=closed,
    )


@mcp_tool(
    name="close_airfoil",
    description=(
        "Close an airfoil for change (in work to closed). Idempotent on a closed airfoil; "
        "there is no way back. A version of an aircraft needs all its airfoils closed."
    ),
)
async def close_airfoil_tool(airfoil_name: str) -> Any:
    return await _call_endpoint(airfoils.close_airfoil, airfoil_name=airfoil_name)


# Wing tools
@mcp_tool(
    name="get_aeroplane_wings",
    description="List all wing names for a specific aeroplane UUID.",
)
async def get_aeroplane_wings_tool(aeroplane_id: UUID4) -> Any:
    return await _call_endpoint(aeroplane_wings.get_aeroplane_wings, aeroplane_id=aeroplane_id)


@mcp_tool(
    name="create_aeroplane_wing",
    description=(
        "Create a new wing for an aeroplane using geometry-only ASB-minimum data. "
        "surface_type (the wing's role) is required; there is exactly one main_wing."
    ),
)
async def create_aeroplane_wing_tool(
    aeroplane_id: UUID4,
    wing_name: str,
    request: schemas.AsbWingGeometryWriteSchema,
) -> Any:
    return await _call_endpoint(
        aeroplane_wings.create_aeroplane_wing,
        aeroplane_id=aeroplane_id,
        wing_name=wing_name,
        request=request,
    )


@mcp_tool(
    name="update_aeroplane_wing",
    description="Overwrite an existing wing with geometry-only ASB-minimum data.",
)
async def update_aeroplane_wing_tool(
    aeroplane_id: UUID4,
    wing_name: str,
    request: schemas.AsbWingGeometryWriteSchema,
) -> Any:
    return await _call_endpoint(
        aeroplane_wings.update_aeroplane_wing,
        aeroplane_id=aeroplane_id,
        wing_name=wing_name,
        request=request,
    )


@mcp_tool(
    name="set_aeroplane_wing_surface_type",
    description=(
        "Set or confirm the role (surface_type) of one wing: main_wing, horizontal_tail, "
        "vertical_tail, v_tail, canard, tandem_wing or winglet. Exactly one wing per aeroplane "
        "is the main_wing; to move the role pass former_main_becomes. Sending the current value "
        "confirms a role that was only proposed."
    ),
)
async def set_aeroplane_wing_surface_type_tool(
    aeroplane_id: UUID4,
    wing_name: str,
    request: schemas.WingSurfaceTypeUpdateSchema,
) -> Any:
    return await _call_endpoint(
        aeroplane_wings.set_aeroplane_wing_surface_type,
        aeroplane_id=aeroplane_id,
        wing_name=wing_name,
        request=request,
    )


@mcp_tool(
    name="get_aeroplane_wing",
    description="Get one wing definition by aeroplane UUID and wing name.",
)
async def get_aeroplane_wing_tool(aeroplane_id: UUID4, wing_name: str) -> Any:
    return await _call_endpoint(
        aeroplane_wings.get_aeroplane_wing,
        aeroplane_id=aeroplane_id,
        wing_name=wing_name,
    )


@mcp_tool(
    name="delete_aeroplane_wing",
    description="Delete one wing from an aeroplane by wing name.",
)
async def delete_aeroplane_wing_tool(aeroplane_id: UUID4, wing_name: str) -> Any:
    return await _call_endpoint(
        aeroplane_wings.delete_aeroplane_wing,
        aeroplane_id=aeroplane_id,
        wing_name=wing_name,
    )


@mcp_tool(
    name="get_wing_cross_sections",
    description="Get all wing cross-sections for a wing as an ordered list.",
)
async def get_wing_cross_sections_tool(aeroplane_id: UUID4, wing_name: str) -> Any:
    return await _call_endpoint(
        aeroplane_wings.get_aeroplane_wing_cross_sections,
        aeroplane_id=aeroplane_id,
        wing_name=wing_name,
    )


@mcp_tool(
    name="delete_all_wing_cross_sections",
    description="Delete all cross-sections from a wing.",
)
async def delete_all_wing_cross_sections_tool(aeroplane_id: UUID4, wing_name: str) -> Any:
    return await _call_endpoint(
        aeroplane_wings.delete_aeroplane_wing_cross_sections,
        aeroplane_id=aeroplane_id,
        wing_name=wing_name,
    )


@mcp_tool(
    name="get_wing_cross_section",
    description="Get one wing cross-section by index.",
)
async def get_wing_cross_section_tool(
    aeroplane_id: UUID4, wing_name: str, cross_section_index: int
) -> Any:
    return await _call_endpoint(
        aeroplane_wings.get_aeroplane_wing_cross_section,
        aeroplane_id=aeroplane_id,
        wing_name=wing_name,
        cross_section_index=cross_section_index,
    )


@mcp_tool(
    name="create_wing_cross_section",
    description="Insert a new wing cross-section at a given index (-1 appends at the end).",
)
async def create_wing_cross_section_tool(
    aeroplane_id: UUID4,
    wing_name: str,
    cross_section_index: int,
    request: schemas.WingXSecGeometryWriteSchema,
) -> Any:
    return await _call_endpoint(
        aeroplane_wings.create_aeroplane_wing_cross_section,
        aeroplane_id=aeroplane_id,
        wing_name=wing_name,
        cross_section_index=cross_section_index,
        request=request,
    )


@mcp_tool(
    name="update_wing_cross_section",
    description="Replace an existing wing cross-section at a specific index.",
)
async def update_wing_cross_section_tool(
    aeroplane_id: UUID4,
    wing_name: str,
    cross_section_index: int,
    request: schemas.WingXSecGeometryWriteSchema,
) -> Any:
    return await _call_endpoint(
        aeroplane_wings.update_aeroplane_wing_cross_section,
        aeroplane_id=aeroplane_id,
        wing_name=wing_name,
        cross_section_index=cross_section_index,
        request=request,
    )


@mcp_tool(
    name="delete_wing_cross_section",
    description="Delete one wing cross-section by index.",
)
async def delete_wing_cross_section_tool(
    aeroplane_id: UUID4, wing_name: str, cross_section_index: int
) -> Any:
    return await _call_endpoint(
        aeroplane_wings.delete_aeroplane_wing_cross_section,
        aeroplane_id=aeroplane_id,
        wing_name=wing_name,
        cross_section_index=cross_section_index,
    )


@mcp_tool(
    name="get_wing_cross_section_control_surface",
    description="Get the control-surface analysis view for one wing cross-section.",
)
async def get_wing_cross_section_control_surface_tool(
    aeroplane_id: UUID4,
    wing_name: str,
    cross_section_index: int,
) -> Any:
    return await _call_endpoint(
        aeroplane_wings.get_aeroplane_wing_cross_section_control_surface,
        aeroplane_id=aeroplane_id,
        wing_name=wing_name,
        cross_section_index=cross_section_index,
    )


@mcp_tool(
    name="patch_wing_cross_section_control_surface",
    description="Create or update the control-surface analysis view for one wing cross-section.",
)
async def patch_wing_cross_section_control_surface_tool(
    aeroplane_id: UUID4,
    wing_name: str,
    cross_section_index: int,
    request: schemas.ControlSurfacePatchSchema,
) -> Any:
    return await _call_endpoint(
        aeroplane_wings.patch_aeroplane_wing_cross_section_control_surface,
        aeroplane_id=aeroplane_id,
        wing_name=wing_name,
        cross_section_index=cross_section_index,
        request=request,
    )


@mcp_tool(
    name="delete_wing_cross_section_control_surface",
    description="Delete the canonical trailing-edge device via the control-surface endpoint.",
)
async def delete_wing_cross_section_control_surface_tool(
    aeroplane_id: UUID4,
    wing_name: str,
    cross_section_index: int,
) -> Any:
    return await _call_endpoint(
        aeroplane_wings.delete_aeroplane_wing_cross_section_control_surface,
        aeroplane_id=aeroplane_id,
        wing_name=wing_name,
        cross_section_index=cross_section_index,
    )


@mcp_tool(
    name="get_wing_cross_section_control_surface_cad_details",
    description="Get CAD details that extend an existing control surface on one wing cross-section.",
)
async def get_wing_cross_section_control_surface_cad_details_tool(
    aeroplane_id: UUID4,
    wing_name: str,
    cross_section_index: int,
) -> Any:
    return await _call_endpoint(
        aeroplane_wings.get_aeroplane_wing_cross_section_control_surface_cad_details,
        aeroplane_id=aeroplane_id,
        wing_name=wing_name,
        cross_section_index=cross_section_index,
    )


@mcp_tool(
    name="patch_wing_cross_section_control_surface_cad_details",
    description="Create or update CAD details for an existing control surface on one wing cross-section.",
)
async def patch_wing_cross_section_control_surface_cad_details_tool(
    aeroplane_id: UUID4,
    wing_name: str,
    cross_section_index: int,
    request: schemas.ControlSurfaceCadDetailsPatchSchema,
) -> Any:
    return await _call_endpoint(
        aeroplane_wings.patch_aeroplane_wing_cross_section_control_surface_cad_details,
        aeroplane_id=aeroplane_id,
        wing_name=wing_name,
        cross_section_index=cross_section_index,
        request=request,
    )


@mcp_tool(
    name="delete_wing_cross_section_control_surface_cad_details",
    description="Delete CAD details while keeping the control surface on one wing cross-section.",
)
async def delete_wing_cross_section_control_surface_cad_details_tool(
    aeroplane_id: UUID4,
    wing_name: str,
    cross_section_index: int,
) -> Any:
    return await _call_endpoint(
        aeroplane_wings.delete_aeroplane_wing_cross_section_control_surface_cad_details,
        aeroplane_id=aeroplane_id,
        wing_name=wing_name,
        cross_section_index=cross_section_index,
    )


@mcp_tool(
    name="get_wing_cross_section_control_surface_cad_details_servo_details",
    description="Get servo details assigned to control-surface CAD details on one wing cross-section.",
)
async def get_wing_cross_section_control_surface_cad_details_servo_details_tool(
    aeroplane_id: UUID4,
    wing_name: str,
    cross_section_index: int,
) -> Any:
    return await _call_endpoint(
        aeroplane_wings.get_aeroplane_wing_cross_section_control_surface_cad_details_servo_details,
        aeroplane_id=aeroplane_id,
        wing_name=wing_name,
        cross_section_index=cross_section_index,
    )


@mcp_tool(
    name="patch_wing_cross_section_control_surface_cad_details_servo_details",
    description="Create or update servo details for control-surface CAD details on one wing cross-section.",
)
async def patch_wing_cross_section_control_surface_cad_details_servo_details_tool(
    aeroplane_id: UUID4,
    wing_name: str,
    cross_section_index: int,
    request: schemas.ControlSurfaceServoDetailsPatchSchema,
) -> Any:
    return await _call_endpoint(
        aeroplane_wings.patch_aeroplane_wing_cross_section_control_surface_cad_details_servo_details,
        aeroplane_id=aeroplane_id,
        wing_name=wing_name,
        cross_section_index=cross_section_index,
        request=request,
    )


@mcp_tool(
    name="delete_wing_cross_section_control_surface_cad_details_servo_details",
    description="Delete servo details from control-surface CAD details on one wing cross-section.",
)
async def delete_wing_cross_section_control_surface_cad_details_servo_details_tool(
    aeroplane_id: UUID4,
    wing_name: str,
    cross_section_index: int,
) -> Any:
    return await _call_endpoint(
        aeroplane_wings.delete_aeroplane_wing_cross_section_control_surface_cad_details_servo_details,
        aeroplane_id=aeroplane_id,
        wing_name=wing_name,
        cross_section_index=cross_section_index,
    )


# Fuselage tools
@mcp_tool(
    name="get_aeroplane_fuselages",
    description="List all fuselage names for a specific aeroplane UUID.",
)
async def get_aeroplane_fuselages_tool(aeroplane_id: UUID4) -> Any:
    return await _call_endpoint(
        aeroplane_fuselages.get_aeroplane_fuselages, aeroplane_id=aeroplane_id
    )


@mcp_tool(
    name="create_aeroplane_fuselage",
    description="Create a new fuselage for an aeroplane using a complete fuselage definition.",
)
async def create_aeroplane_fuselage_tool(
    aeroplane_id: UUID4,
    fuselage_name: str,
    request: schemas.FuselageSchema,
) -> Any:
    return await _call_endpoint(
        aeroplane_fuselages.create_aeroplane_fuselage,
        aeroplane_id=aeroplane_id,
        fuselage_name=fuselage_name,
        request=request,
    )


@mcp_tool(
    name="update_aeroplane_fuselage",
    description="Overwrite an existing fuselage with a full replacement fuselage definition.",
)
async def update_aeroplane_fuselage_tool(
    aeroplane_id: UUID4,
    fuselage_name: str,
    request: schemas.FuselageSchema,
) -> Any:
    return await _call_endpoint(
        aeroplane_fuselages.update_aeroplane_fuselage,
        aeroplane_id=aeroplane_id,
        fuselage_name=fuselage_name,
        request=request,
    )


@mcp_tool(
    name="get_aeroplane_fuselage",
    description="Get one fuselage definition by aeroplane UUID and fuselage name.",
)
async def get_aeroplane_fuselage_tool(aeroplane_id: UUID4, fuselage_name: str) -> Any:
    return await _call_endpoint(
        aeroplane_fuselages.get_aeroplane_fuselage,
        aeroplane_id=aeroplane_id,
        fuselage_name=fuselage_name,
    )


@mcp_tool(
    name="delete_aeroplane_fuselage",
    description="Delete one fuselage from an aeroplane by fuselage name.",
)
async def delete_aeroplane_fuselage_tool(aeroplane_id: UUID4, fuselage_name: str) -> Any:
    return await _call_endpoint(
        aeroplane_fuselages.delete_aeroplane_fuselage,
        aeroplane_id=aeroplane_id,
        fuselage_name=fuselage_name,
    )


@mcp_tool(
    name="get_fuselage_cross_sections",
    description="Get all fuselage cross-sections for one fuselage.",
)
async def get_fuselage_cross_sections_tool(aeroplane_id: UUID4, fuselage_name: str) -> Any:
    return await _call_endpoint(
        aeroplane_fuselages.get_aeroplane_fuselage_cross_sections,
        aeroplane_id=aeroplane_id,
        fuselage_name=fuselage_name,
    )


@mcp_tool(
    name="delete_all_fuselage_cross_sections",
    description="Delete all cross-sections from a fuselage.",
)
async def delete_all_fuselage_cross_sections_tool(aeroplane_id: UUID4, fuselage_name: str) -> Any:
    return await _call_endpoint(
        aeroplane_fuselages.delete_aeroplane_fuselage_cross_sections,
        aeroplane_id=aeroplane_id,
        fuselage_name=fuselage_name,
    )


@mcp_tool(
    name="get_fuselage_cross_section",
    description="Get one fuselage cross-section by index.",
)
async def get_fuselage_cross_section_tool(
    aeroplane_id: UUID4, fuselage_name: str, cross_section_index: int
) -> Any:
    return await _call_endpoint(
        aeroplane_fuselages.get_aeroplane_fuselage_cross_section,
        aeroplane_id=aeroplane_id,
        fuselage_name=fuselage_name,
        cross_section_index=cross_section_index,
    )


@mcp_tool(
    name="create_fuselage_cross_section",
    description="Insert a new fuselage cross-section at a given index (-1 appends at the end).",
)
async def create_fuselage_cross_section_tool(
    aeroplane_id: UUID4,
    fuselage_name: str,
    cross_section_index: int,
    request: schemas.FuselageXSecSuperEllipseSchema,
) -> Any:
    return await _call_endpoint(
        aeroplane_fuselages.create_aeroplane_fuselage_cross_section,
        aeroplane_id=aeroplane_id,
        fuselage_name=fuselage_name,
        cross_section_index=cross_section_index,
        request=request,
    )


@mcp_tool(
    name="update_fuselage_cross_section",
    description="Replace an existing fuselage cross-section at a specific index.",
)
async def update_fuselage_cross_section_tool(
    aeroplane_id: UUID4,
    fuselage_name: str,
    cross_section_index: int,
    request: schemas.FuselageXSecSuperEllipseSchema,
) -> Any:
    return await _call_endpoint(
        aeroplane_fuselages.update_aeroplane_fuselage_cross_section,
        aeroplane_id=aeroplane_id,
        fuselage_name=fuselage_name,
        cross_section_index=cross_section_index,
        request=request,
    )


@mcp_tool(
    name="delete_fuselage_cross_section",
    description="Delete one fuselage cross-section by index.",
)
async def delete_fuselage_cross_section_tool(
    aeroplane_id: UUID4, fuselage_name: str, cross_section_index: int
) -> Any:
    return await _call_endpoint(
        aeroplane_fuselages.delete_aeroplane_fuselage_cross_section,
        aeroplane_id=aeroplane_id,
        fuselage_name=fuselage_name,
        cross_section_index=cross_section_index,
    )


# CAD export tools
@mcp_tool(
    name="create_wing_loft_export",
    description="Start an asynchronous wing export task for one aeroplane wing and selected export format.",
)
async def create_wing_loft_export_tool(
    aeroplane_id: UUID4,
    wing_name: str,
    creator_url_type: CreatorUrlType = CreatorUrlType.WING_LOFT,
    exporter_url_type: ExporterUrlType = ExporterUrlType.STL,
    leading_edge_offset_factor: float = 0.1,
    trailing_edge_offset_factor: float = 0.15,
    aeroplane_settings: AeroplaneSettings | None = None,
) -> Any:
    return await _call_endpoint(
        cad.create_wing_loft,
        aeroplane_id=aeroplane_id,
        wing_name=wing_name,
        creator_url_type=creator_url_type,
        exporter_url_type=exporter_url_type,
        leading_edge_offset_factor=leading_edge_offset_factor,
        trailing_edge_offset_factor=trailing_edge_offset_factor,
        aeroplane_settings=aeroplane_settings,
    )


@mcp_tool(
    name="get_aeroplane_task_status",
    description="Get the current status of an asynchronous CAD export task.",
)
async def get_aeroplane_task_status_tool(aeroplane_id: str) -> Any:
    return await _call_endpoint(cad.get_aeroplane_task_status, aeroplane_id=aeroplane_id)


@mcp_tool(
    name="download_export_zip",
    description="Get a ZIP export as resource URI and public URL.",
)
async def download_export_zip_tool(aeroplane_id: str, ctx: Context = None) -> Any:
    payload = await _call_endpoint(
        cad.download_aeroplane_zip,
        aeroplane_id=aeroplane_id,
        request=None,
        settings=get_settings(),
    )
    if not isinstance(payload, dict) or "url" not in payload:
        raise ValueError(f"Unexpected ZIP payload: {payload!r}")

    zip_path = resolve_tmp_path_from_known_output(payload)
    public_base_url = resolve_public_base_url(ctx)
    entry = register_file_asset(
        zip_path,
        mime_type=payload.get("mime_type", payload.get("media_type", "application/zip")),
        kind="data",
        filename=payload.get("filename"),
        base_url=public_base_url,
    )
    return _asset_payload(entry)


# Aero analysis tools (implemented endpoints only)
@mcp_tool(
    name="analyze_wing_aerodynamics",
    description="Run aerodynamic analysis for one wing at a specific operating point using the selected analysis tool.",
)
async def analyze_wing_aerodynamics_tool(
    aeroplane_id: UUID4,
    wing_name: str,
    operating_point: OperatingPointSchema,
    analysis_tool: AnalysisToolUrlType,
) -> Any:
    return await _call_endpoint(
        aeroanalysis.analyze_wing_post,
        aeroplane_id=aeroplane_id,
        wing_name=wing_name,
        operating_point=operating_point,
        analysis_tool=analysis_tool,
    )


@mcp_tool(
    name="analyze_airplane_at_operating_point",
    description="Run full-airplane aerodynamic analysis at a specific operating point using the selected analysis tool.",
)
async def analyze_airplane_at_operating_point_tool(
    aeroplane_id: UUID4,
    operating_point: OperatingPointSchema,
    analysis_tool: AnalysisToolUrlType,
) -> Any:
    return await _call_endpoint(
        aeroanalysis.analyze_airplane_post,
        aeroplane_id=aeroplane_id,
        operating_point=operating_point,
        analysis_tool=analysis_tool,
    )


@mcp_tool(
    name="analyze_alpha_sweep",
    description="Run an angle-of-attack sweep analysis for one aeroplane.",
)
async def analyze_alpha_sweep_tool(aeroplane_id: UUID4, sweep_request: AlphaSweepRequest) -> Any:
    return await _call_endpoint(
        aeroanalysis.analyze_airplane_alpha_sweep,
        aeroplane_id=aeroplane_id,
        sweep_request=sweep_request,
    )


@mcp_tool(
    name="analyze_alpha_sweep_diagram",
    description="Generate an angle-of-attack sweep diagram as resource URI and public URL.",
)
async def analyze_alpha_sweep_diagram_tool(
    aeroplane_id: UUID4,
    sweep_request: AlphaSweepRequest,
    ctx: Context = None,
) -> Any:
    payload = await _call_endpoint(
        aeroanalysis.analyze_airplane_alpha_sweep_diagram,
        aeroplane_id=aeroplane_id,
        sweep_request=sweep_request,
        request=None,
        settings=get_settings(),
    )
    diagram_path = resolve_tmp_path_from_known_output(payload)
    entry = register_file_asset(
        diagram_path,
        mime_type=_MIME_IMAGE_PNG,
        kind="img",
        base_url=resolve_public_base_url(ctx),
    )
    return _asset_payload(entry)


@mcp_tool(
    name="analyze_parameter_sweep",
    description="Run a parameter sweep for one variable (alpha, velocity, beta, p, q, or r).",
)
async def analyze_parameter_sweep_tool(
    aeroplane_id: UUID4, sweep_request: SimpleSweepRequest
) -> Any:
    return await _call_endpoint(
        aeroanalysis.analyze_airplane_simple_sweep,
        aeroplane_id=aeroplane_id,
        sweep_request=sweep_request,
    )


@mcp_tool(
    name="get_aeroplane_three_view",
    description="Generate a three-view image as resource URI and public URL.",
)
async def get_aeroplane_three_view_tool(aeroplane_id: UUID4, ctx: Context = None) -> Any:
    payload = await _call_endpoint(
        aeroanalysis.get_aeroplane_three_view_url,
        aeroplane_id=aeroplane_id,
        request=None,
        settings=get_settings(),
    )
    image_path = resolve_tmp_path_from_known_output(payload)
    entry = register_file_asset(
        image_path,
        mime_type=payload.get("mime_type", _MIME_IMAGE_PNG)
        if isinstance(payload, dict)
        else _MIME_IMAGE_PNG,
        kind="img",
        base_url=resolve_public_base_url(ctx),
    )
    return _asset_payload(entry)


# Stability tools
@mcp_tool(
    name="get_stability",
    description="Get the last cached stability analysis result for an aeroplane. "
    "Returns neutral point, static margin, CG range, and stability class "
    "without triggering a new computation.",
)
async def get_stability_tool(aeroplane_id: UUID4) -> Any:
    return await _call_endpoint(
        aeroanalysis.get_cached_stability,
        aeroplane_id=aeroplane_id,
    )


@mcp_tool(
    name="compute_stability",
    description="Compute fresh stability analysis for an aeroplane using the specified solver. "
    "Returns neutral point, static margin, CG range, stability derivatives, and "
    "persists the result for future get_stability calls.",
)
async def compute_stability_tool(
    aeroplane_id: UUID4,
    operating_point: OperatingPointSchema,
    analysis_tool: AnalysisToolUrlType,
) -> Any:
    return await _call_endpoint(
        aeroanalysis.get_stability_summary,
        aeroplane_id=aeroplane_id,
        operating_point=operating_point,
        analysis_tool=analysis_tool,
    )


# Operating-point tools
@mcp_tool(
    name="generate_default_operating_point_set",
    description="Generate a default operating-point set for an aircraft UUID from its assigned flight profile.",
)
async def generate_default_operating_point_set_tool(
    aircraft_id: UUID4,
    request: GenerateOperatingPointSetRequest | None = None,
) -> Any:
    return await _call_endpoint(
        operating_points.generate_default_operating_point_set,
        aircraft_id=aircraft_id,
        request=request or GenerateOperatingPointSetRequest(),
    )


@mcp_tool(
    name="trim_operating_point",
    description="Trim one operating point for an aircraft using the same trim logic as default operating-point generation.",
)
async def trim_operating_point_tool(
    aircraft_id: UUID4,
    request: TrimOperatingPointRequest,
) -> Any:
    return await _call_endpoint(
        operating_points.trim_operating_point,
        aircraft_id=aircraft_id,
        request=request,
    )


@mcp_tool(
    name="avl_trim_operating_point",
    description="Run AVL trim analysis using indirect constraints. "
    "Finds control deflections (or alpha/beta) that achieve target aerodynamic parameters. "
    "Example: trim elevator to zero pitching moment.",
)
async def avl_trim_operating_point_tool(
    aircraft_id: UUID4,
    request: AVLTrimRequest,
) -> Any:
    return await _call_endpoint(
        operating_points.avl_trim_operating_point,
        aircraft_id=aircraft_id,
        request=request,
    )


# Flight-envelope tools
@mcp_tool(
    name="get_flight_envelope",
    description="Get the cached flight envelope (V-n diagram, KPIs) for an aircraft.",
)
async def get_flight_envelope_tool(aeroplane_id: UUID4) -> Any:
    from app.api.v2.endpoints.aeroplane.flight_envelope import get_flight_envelope

    return await _call_endpoint(get_flight_envelope, aeroplane_id=aeroplane_id)


@mcp_tool(
    name="compute_flight_envelope",
    description="Compute or recompute the flight envelope for an aircraft. "
    "Returns V-n curves and performance KPIs.",
)
async def compute_flight_envelope_tool(aeroplane_id: UUID4) -> Any:
    from app.api.v2.endpoints.aeroplane.flight_envelope import (
        compute_flight_envelope_endpoint,
    )

    return await _call_endpoint(compute_flight_envelope_endpoint, aeroplane_id=aeroplane_id)


@mcp_tool(
    name="create_operating_point",
    description="Create and persist one stored operating point record.",
)
async def create_operating_point_tool(op_data: StoredOperatingPointCreate) -> Any:
    return await _call_endpoint(operating_points.create_operating_point, op_data=op_data)


@mcp_tool(
    name="list_operating_points",
    description="List stored operating points, optionally filtered by aircraft UUID with pagination.",
)
async def list_operating_points_tool(
    aircraft_id: UUID4 | None = None,
    skip: int = 0,
    limit: int = 200,
) -> Any:
    return await _call_endpoint(
        operating_points.list_operating_points,
        aircraft_id=aircraft_id,
        skip=skip,
        limit=limit,
    )


@mcp_tool(
    name="get_operating_point",
    description="Get one stored operating point by numeric operating-point ID.",
)
async def get_operating_point_tool(op_id: int) -> Any:
    return await _call_endpoint(operating_points.read_operating_point, op_id=op_id)


@mcp_tool(
    name="update_operating_point",
    description="Replace one stored operating point by numeric operating-point ID.",
)
async def update_operating_point_tool(op_id: int, op_data: StoredOperatingPointCreate) -> Any:
    return await _call_endpoint(
        operating_points.update_operating_point, op_id=op_id, op_data=op_data
    )


@mcp_tool(
    name="delete_operating_point",
    description="Delete one stored operating point by numeric operating-point ID.",
)
async def delete_operating_point_tool(op_id: int) -> Any:
    return await _call_endpoint(operating_points.delete_operating_point, op_id=op_id)


@mcp_tool(
    name="create_operating_pointset",
    description="Create and persist an operating-point set with references to stored operating points.",
)
async def create_operating_pointset_tool(opset_data: OperatingPointSetSchema) -> Any:
    return await _call_endpoint(operating_points.create_operating_pointset, opset_data=opset_data)


@mcp_tool(
    name="list_operating_pointsets",
    description="List stored operating-point sets, optionally filtered by aircraft UUID with pagination.",
)
async def list_operating_pointsets_tool(
    aircraft_id: UUID4 | None = None,
    skip: int = 0,
    limit: int = 200,
) -> Any:
    return await _call_endpoint(
        operating_points.list_operating_pointsets,
        aircraft_id=aircraft_id,
        skip=skip,
        limit=limit,
    )


@mcp_tool(
    name="get_operating_pointset",
    description="Get one operating-point set by numeric set ID.",
)
async def get_operating_pointset_tool(opset_id: int) -> Any:
    return await _call_endpoint(operating_points.read_operating_pointset, opset_id=opset_id)


@mcp_tool(
    name="update_operating_pointset",
    description="Replace one operating-point set by numeric set ID.",
)
async def update_operating_pointset_tool(opset_id: int, opset_data: OperatingPointSetSchema) -> Any:
    return await _call_endpoint(
        operating_points.update_operating_pointset,
        opset_id=opset_id,
        opset_data=opset_data,
    )


@mcp_tool(
    name="delete_operating_pointset",
    description="Delete one operating-point set by numeric set ID.",
)
async def delete_operating_pointset_tool(opset_id: int) -> Any:
    return await _call_endpoint(operating_points.delete_operating_pointset, opset_id=opset_id)


# Flight-profile tools
@mcp_tool(
    name="create_flight_profile",
    description="Create a new RC flight profile intent and return the persisted profile.",
)
async def create_flight_profile_tool(payload: RCFlightProfileCreate) -> Any:
    return await _call_endpoint(flight_profiles.create_flight_profile, payload=payload)


@mcp_tool(
    name="list_flight_profiles",
    description="List RC flight profiles with optional type filtering and pagination.",
)
async def list_flight_profiles_tool(
    profile_type: FlightProfileType | None = None,
    skip: int = 0,
    limit: int = 100,
) -> Any:
    return await _call_endpoint(
        flight_profiles.list_flight_profiles,
        profile_type=profile_type,
        skip=skip,
        limit=limit,
    )


@mcp_tool(
    name="get_flight_profile",
    description="Get a single RC flight profile by numeric profile ID.",
)
async def get_flight_profile_tool(profile_id: int) -> Any:
    return await _call_endpoint(flight_profiles.get_flight_profile, profile_id=profile_id)


@mcp_tool(
    name="update_flight_profile",
    description="Patch an existing RC flight profile by numeric profile ID.",
)
async def update_flight_profile_tool(profile_id: int, payload: RCFlightProfileUpdate) -> Any:
    return await _call_endpoint(
        flight_profiles.update_flight_profile,
        profile_id=profile_id,
        payload=payload,
    )


@mcp_tool(
    name="delete_flight_profile",
    description="Delete an RC flight profile by numeric profile ID.",
)
async def delete_flight_profile_tool(profile_id: int) -> Any:
    return await _call_endpoint(flight_profiles.delete_flight_profile, profile_id=profile_id)


@mcp_tool(
    name="assign_flight_profile_to_aeroplane",
    description="Assign a flight profile to an aeroplane UUID, replacing any existing assignment.",
)
async def assign_flight_profile_to_aeroplane_tool(aeroplane_id: UUID4, profile_id: int) -> Any:
    return await _call_endpoint(
        flight_profiles.assign_flight_profile_to_aeroplane,
        aeroplane_id=aeroplane_id,
        profile_id=profile_id,
    )


@mcp_tool(
    name="detach_flight_profile_from_aeroplane",
    description="Detach the currently assigned flight profile from an aeroplane UUID.",
)
async def detach_flight_profile_from_aeroplane_tool(aeroplane_id: UUID4) -> Any:
    return await _call_endpoint(
        flight_profiles.detach_flight_profile_from_aeroplane, aeroplane_id=aeroplane_id
    )


# Design assumption tools
@mcp_tool(
    name="seed_design_assumptions",
    description="Seed default design assumptions for an aeroplane (idempotent).",
)
async def seed_design_assumptions_tool(aeroplane_id: UUID4) -> Any:
    return await _call_endpoint(
        design_assumptions.seed_assumptions_endpoint, aeroplane_id=aeroplane_id
    )


@mcp_tool(
    name="get_design_assumptions",
    description="Get all design assumptions for an aeroplane with divergence info.",
)
async def get_design_assumptions_tool(aeroplane_id: UUID4) -> Any:
    return await _call_endpoint(
        design_assumptions.list_assumptions_endpoint, aeroplane_id=aeroplane_id
    )


@mcp_tool(
    name="set_design_assumption",
    description="Update the estimate value of a design assumption parameter.",
)
async def set_design_assumption_tool(
    aeroplane_id: UUID4, param_name: str, body: AssumptionWrite
) -> Any:
    return await _call_endpoint(
        design_assumptions.update_assumption_endpoint,
        aeroplane_id=aeroplane_id,
        param_name=param_name,
        body=body,
    )


@mcp_tool(
    name="switch_assumption_source",
    description="Switch a design assumption between ESTIMATE and CALCULATED.",
)
async def switch_assumption_source_tool(
    aeroplane_id: UUID4, param_name: str, body: AssumptionSourceSwitch
) -> Any:
    return await _call_endpoint(
        design_assumptions.switch_source_endpoint,
        aeroplane_id=aeroplane_id,
        param_name=param_name,
        body=body,
    )


MCP_TOOL_NAMES: tuple[str, ...] = tuple(spec.name for spec in TOOL_SPECS)


def create_mcp_server() -> FastMCP:
    """Create a native FastMCP server with explicitly registered tools and resources."""
    mcp = FastMCP(name="da3dalus-cad-tools")

    for spec in TOOL_SPECS:
        mcp.tool(name=spec.name, description=spec.description)(spec.handler)

    mcp.resource(
        "img://{asset_id}",
        name="image_asset",
        description="Read a generated image asset by asset ID.",
        mime_type=_MIME_IMAGE_PNG,
    )(read_image_asset)

    mcp.resource(
        "data://{asset_id}",
        name="data_asset",
        description="Read a generated HTML or ZIP asset by asset ID.",
        mime_type="application/octet-stream",
    )(read_data_asset)

    return mcp


mcp: FastMCP | None = None


def get_mcp() -> FastMCP:
    global mcp
    if mcp is None:
        mcp = create_mcp_server()
    return mcp


def create_mcp_http_app(path: str = "/"):
    """Create an ASGI app that can be mounted into the main FastAPI server."""
    return get_mcp().http_app(path=path)


def run_mcp_server() -> None:
    """Start the FastMCP server as a standalone HTTP service."""
    server = get_mcp()
    server.run(transport="http", host="0.0.0.0", port=8001, path="/mcp")


mcp = get_mcp()


if __name__ == "__main__":
    run_mcp_server()
