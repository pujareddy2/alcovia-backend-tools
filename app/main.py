"""FastAPI application entry point for the Alcovia tool-layer backend."""

from __future__ import annotations

import os

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.config import SEED_DATA_DIR, get_storage_paths
from app.routes import router
from app.schemas import ToolError, ToolResponse
from app.security.permissions import PermissionChecker
from app.storage.json_store import JsonStore


def create_app(store: JsonStore | None = None) -> FastAPI:
    """Create and configure the FastAPI application."""
    app = FastAPI(
        title="Alcovia Tools Backend",
        description="Tool layer for the Alcovia assistant.",
        version="0.1.0",
    )
    if store is None:
        data_dir, backup_dir, actions_log_path = get_storage_paths()
        resolved_store = JsonStore(
            data_dir=data_dir,
            backup_dir=backup_dir,
            actions_log_path=actions_log_path,
            seed_dir=SEED_DATA_DIR,
        )
        resolved_store.bootstrap()
    else:
        resolved_store = store

    resolved_store.ensure_backup()
    app.state.store = resolved_store
    app.state.permissions = PermissionChecker(resolved_store)
    app.include_router(router)

    @app.exception_handler(RequestValidationError)
    async def validation_exception_handler(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        parts = []
        for err in exc.errors():
            loc = ".".join(str(p) for p in err.get("loc", ()) if p != "body") or "request"
            parts.append(f"{loc}: {err.get('msg', 'invalid input')}")
        body = ToolResponse(
            ok=False,
            error=ToolError(
                code="invalid_request",
                message="; ".join(parts) if parts else "Invalid request payload.",
            ),
        ).model_dump(exclude_none=True)
        return JSONResponse(status_code=400, content=body)

    return app


app = create_app()


if __name__ == "__main__":
    import uvicorn

    port = int(os.getenv("PORT", "8000"))
    uvicorn.run("app.main:app", host="0.0.0.0", port=port)
