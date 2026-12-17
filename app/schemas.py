"""Pydantic v2 schemas for API envelopes, health checks, and dataset models."""

from __future__ import annotations

from typing import Any, Literal
from pydantic import BaseModel, ConfigDict, Field, StrictStr

Role = Literal["teen", "parent", "coach"]
ErrorCode = Literal["forbidden", "not_found", "invalid_request", "needs_clarification"]
StudentStatus = Literal["active", "paused"]
SessionStatus = Literal["scheduled", "completed", "cancelled"]
MilestoneStatus = Literal["done", "in_progress", "not_started"]
FaqAudience = Literal["all", "internal"]


class ToolRequest(BaseModel):
    """Standard request envelope for tool invocations."""

    caller_id: StrictStr = Field(..., min_length=1, description="Authenticated caller ID.")
    role: StrictStr = Field(..., min_length=1, description="Authenticated caller role.")
    args: dict[str, Any] = Field(default_factory=dict, description="Tool-specific arguments.")


class ToolError(BaseModel):
    """Standard error payload returned when a tool call fails."""

    code: ErrorCode
    message: str


class ToolResponse(BaseModel):
    """Standard response envelope for tool invocations."""

    ok: bool
    data: dict[str, Any] | None = None
    error: ToolError | None = None


class ServiceStatusResponse(BaseModel):
    """Basic root endpoint response."""

    status: Literal["ok"] = "ok"
    service: str
    version: str


class HealthResponse(BaseModel):
    """Health check response verifying dataset availability and meta.json clock."""

    status: Literal["healthy", "unhealthy"]
    service: str
    reference_now: str
    timezone: str
    datasets: dict[str, int]


class MetaRecord(BaseModel):
    now: str
    timezone: str
    note: str


class CoachRecord(BaseModel):
    coach_id: str
    name: str
    email: str
    student_ids: list[str]


class ParentRecord(BaseModel):
    parent_id: str
    name: str
    student_ids: list[str]
    phone: str
    email: str


class StudentRecord(BaseModel):
    student_id: str
    name: str
    grade: int
    coach_id: str
    parent_ids: list[str]
    status: StudentStatus
    joined_on: str
    phone: str


class StudentSummary(BaseModel):
    student_id: str
    name: str
    grade: int
    coach_id: str
    status: StudentStatus


class MilestoneRecord(BaseModel):
    milestone_id: str
    title: str
    status: MilestoneStatus
    due_date: str


class GoalRecord(BaseModel):
    goal_id: str
    title: str
    milestones: list[MilestoneRecord]


class RoadmapRecord(BaseModel):
    student_id: str
    updated_at: str
    goals: list[GoalRecord]


class SessionRecord(BaseModel):
    session_id: str
    student_id: str
    mentor_id: str
    mentor_name: str
    type: str
    start: str
    duration_min: int
    status: SessionStatus
    internal_note: str | None = None
    summary_for_family: str | None = None


class SessionView(BaseModel):
    session_id: str
    student_id: str
    type: str
    mentor_name: str
    start: str
    duration_min: int
    status: SessionStatus
    summary: str | None = None


class ProgressLogRecord(BaseModel):
    log_id: str
    student_id: str
    date: str
    text: str
    logged_by: str


class ProgressEntryView(BaseModel):
    log_id: str
    student_id: str
    date: str
    text: str


class FaqRecord(BaseModel):
    faq_id: str
    question: str
    answer: str
    category: str
    updated_at: str
    audience: FaqAudience


class FaqResultView(BaseModel):
    faq_id: str
    question: str
    answer: str
    updated_at: str


class TaskView(BaseModel):
    task_id: str
    student_id: str
    coach_id: str
    reason: str


class FeedbackView(BaseModel):
    feedback_id: str
    student_id: str


class ToolDefinition(BaseModel):
    """Schema metadata returned by GET /tools for model tool selection."""

    name: str
    description: str
    required: list[str]
    optional: list[str]
    parameters: dict[str, Any]


class ListStudentsArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: StrictStr | None = None


class GetRoadmapArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    student_id: StrictStr = Field(..., min_length=1)


class ListSessionsArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    student_id: StrictStr = Field(..., min_length=1)
    status: Literal["upcoming", "past"] | None = None


class GetProgressArgs(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)
    student_id: StrictStr = Field(..., min_length=1)
    from_date: StrictStr | None = Field(default=None, alias="from")
    to_date: StrictStr | None = Field(default=None, alias="to")


class SearchFaqsArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    query: StrictStr = Field(..., min_length=1)


class RescheduleSessionArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    session_id: StrictStr = Field(..., min_length=1)
    new_datetime: StrictStr = Field(..., min_length=1)


class EscalateToCoachArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    student_id: StrictStr = Field(..., min_length=1)
    reason: StrictStr = Field(..., min_length=1)
    summary: StrictStr = Field(..., min_length=1)


class LogFeedbackArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    student_id: StrictStr = Field(..., min_length=1)
    text: StrictStr = Field(..., min_length=1)
