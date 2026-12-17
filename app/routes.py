"""API route definitions for health, tool discovery, tool execution, and reset."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse

from app.schemas import (
    HealthResponse,
    ServiceStatusResponse,
    ToolDefinition,
    ToolError,
    ToolRequest,
    ToolResponse,
)
from app.security.permissions import AccessControlError, PermissionChecker
from app.services import ToolServiceError
from app.services.registry import TOOLS, get_tool_definitions
from app.storage.json_store import JsonStore, StorageError

router = APIRouter()


def get_store(request: Request) -> JsonStore:
    """Retrieve the configured JsonStore instance from application state."""
    return request.app.state.store


def get_permissions(request: Request) -> PermissionChecker:
    """Retrieve the centralized PermissionChecker instance from application state."""
    return request.app.state.permissions


@router.get("/", response_model=ServiceStatusResponse, tags=["health"])
def root() -> ServiceStatusResponse:
    """Return basic service status metadata."""
    return ServiceStatusResponse(
        status="ok",
        service="alcovia-tools-backend",
        version="0.1.0",
    )


@router.get("/health", response_model=HealthResponse, tags=["health"])
def health_check(store: JsonStore = Depends(get_store)) -> HealthResponse:
    """Verify all nine JSON datasets are accessible and return the meta.json clock."""
    try:
        counts = store.load_all_counts()
        meta = store.load("meta")
        ref_now = store.get_reference_now()
    except (StorageError, ValueError) as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    return HealthResponse(
        status="healthy",
        service="alcovia-tools-backend",
        reference_now=ref_now.isoformat(),
        timezone=meta.get("timezone", "Asia/Kolkata"),
        datasets=counts,
    )


@router.get("/tools", response_model=list[ToolDefinition], tags=["tools"])
def list_tools() -> list[ToolDefinition]:
    """Return tool names, descriptions, and argument JSON schemas for AI callers."""
    return get_tool_definitions()


@router.post(
    "/tools/{tool_name}",
    response_model=ToolResponse,
    response_model_exclude_none=True,
    tags=["tools"],
)
def invoke_tool(
    tool_name: str,
    payload: ToolRequest,
    store: JsonStore = Depends(get_store),
    permissions: PermissionChecker = Depends(get_permissions),
) -> ToolResponse | JSONResponse:
    """Execute a registered Alcovia tool with centralized permission and schema checks."""
    registered = TOOLS.get(tool_name)
    if registered is None:
        return JSONResponse(
            status_code=404,
            content=ToolResponse(
                ok=False,
                error=ToolError(
                    code="not_found",
                    message=f"Unknown tool: {tool_name!r}.",
                ),
            ).model_dump(exclude_none=True),
        )

    try:
        data = registered.handler(
            store,
            permissions,
            payload.caller_id,
            payload.role,
            payload.args,
        )
        return ToolResponse(ok=True, data=data)
    except AccessControlError as exc:
        return ToolResponse(
            ok=False,
            error=ToolError(code=exc.code, message=str(exc)),  # type: ignore[arg-type]
        )
    except ToolServiceError as exc:
        return ToolResponse(
            ok=False,
            error=ToolError(code=exc.code, message=exc.message),
        )
    except StorageError as exc:
        raise HTTPException(status_code=500, detail="Data storage error.") from exc


@router.post(
    "/reset",
    response_model=ToolResponse,
    response_model_exclude_none=True,
    tags=["admin"],
)
def reset_state(store: JsonStore = Depends(get_store)) -> ToolResponse:
    """Restore original datasets from backups and clear actions_log.jsonl."""
    try:
        restored = store.restore_backups()
        store.clear_action_log()
    except StorageError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc

    return ToolResponse(
        ok=True,
        data={
            "restored": restored,
            "action_log_cleared": True,
        },
    )
