"""Service layer package and shared validation/error helpers for Alcovia tools."""

from __future__ import annotations

from typing import TypeVar

from pydantic import BaseModel, ValidationError

from app.schemas import ErrorCode

TModel = TypeVar("TModel", bound=BaseModel)


class ToolServiceError(Exception):
    """Domain error raised by tool services with an assignment error code."""

    def __init__(self, code: ErrorCode, message: str) -> None:
        super().__init__(message)
        self.code: ErrorCode = code
        self.message = message


def parse_tool_args(model_cls: type[TModel], raw_args: dict) -> TModel:
    """Validate tool arguments with Pydantic and convert failures to invalid_request."""
    if not isinstance(raw_args, dict):
        raise ToolServiceError("invalid_request", "Arguments ('args') must be a JSON object.")
    try:
        return model_cls.model_validate(raw_args)
    except ValidationError as exc:
        messages = []
        for err in exc.errors():
            loc = ".".join(str(part) for part in err.get("loc", ())) or "args"
            messages.append(f"{loc}: {err.get('msg', 'invalid value')}")
        raise ToolServiceError("invalid_request", "; ".join(messages)) from exc
