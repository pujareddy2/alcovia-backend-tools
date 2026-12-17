"""Central tool registry mapping tool names to handlers and AI-ready schemas."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable

from app.schemas import ToolDefinition
from app.security.permissions import PermissionChecker
from app.services.actions import escalate_to_coach, log_feedback
from app.services.faqs import search_faqs
from app.services.progress import get_progress
from app.services.roadmap import get_roadmap
from app.services.sessions import list_sessions, reschedule_session
from app.services.students import list_students
from app.storage.json_store import JsonStore

ToolHandler = Callable[
    [JsonStore, PermissionChecker, str, str, dict[str, Any]],
    dict[str, Any],
]


@dataclass(frozen=True)
class RegisteredTool:
    definition: ToolDefinition
    handler: ToolHandler


TOOLS: dict[str, RegisteredTool] = {
    "list_students": RegisteredTool(
        definition=ToolDefinition(
            name="list_students",
            description=(
                "Use this tool first when you need to discover which students the caller is authorized "
                "to act for or resolve a student name to a student_id. Parents see only their linked "
                "children, coaches see only their assigned students, and teens see only themselves. "
                "Returns student_id, name, grade, coach_id, and status; does not expose phone numbers or parent IDs."
            ),
            required=[],
            optional=["name"],
            parameters={
                "type": "object",
                "properties": {
                    "name": {
                        "type": "string",
                        "description": (
                            "Optional full or partial student name for case-insensitive matching "
                            "(e.g., 'Aarav' or 'Verma'). Omit to list all authorized students."
                        ),
                    }
                },
                "required": [],
                "additionalProperties": False,
            },
        ),
        handler=list_students,
    ),
    "get_roadmap": RegisteredTool(
        definition=ToolDefinition(
            name="get_roadmap",
            description=(
                "Retrieve a student's personal learning roadmap, including goals, milestones, statuses "
                "('done', 'in_progress', 'not_started'), and due dates. Call this when asked what goals "
                "a student is working on, what is completed, or what milestones remain. Returns 'not_found' "
                "if the student does not have a roadmap yet."
            ),
            required=["student_id"],
            optional=[],
            parameters={
                "type": "object",
                "properties": {
                    "student_id": {
                        "type": "string",
                        "minLength": 1,
                        "description": "Target student ID (e.g., 'ST001').",
                    }
                },
                "required": ["student_id"],
                "additionalProperties": False,
            },
        ),
        handler=get_roadmap,
    ),
    "list_sessions": RegisteredTool(
        definition=ToolDefinition(
            name="list_sessions",
            description=(
                "List a student's mentoring sessions sorted earliest first, using meta.json 'now' as the "
                "reference clock. Use status='upcoming' for future scheduled sessions, status='past' for "
                "sessions that have already occurred, or omit status for the full session history. "
                "Returns family-safe summaries only and excludes internal mentor notes."
            ),
            required=["student_id"],
            optional=["status"],
            parameters={
                "type": "object",
                "properties": {
                    "student_id": {
                        "type": "string",
                        "minLength": 1,
                        "description": "Target student ID (e.g., 'ST001').",
                    },
                    "status": {
                        "type": "string",
                        "enum": ["upcoming", "past"],
                        "description": "Optional time filter: 'upcoming', 'past', or omit for all sessions.",
                    },
                },
                "required": ["student_id"],
                "additionalProperties": False,
            },
        ),
        handler=list_sessions,
    ),
    "get_progress": RegisteredTool(
        definition=ToolDefinition(
            name="get_progress",
            description=(
                "Retrieve a student's dated progress log entries sorted chronologically, optionally "
                "filtered by an inclusive date range ('from' and 'to'). Call this to check recent weekly "
                "updates or notes logged by the coach. Supports 'YYYY-MM-DD' and 'DD/MM/YYYY' date inputs."
            ),
            required=["student_id"],
            optional=["from", "to"],
            parameters={
                "type": "object",
                "properties": {
                    "student_id": {
                        "type": "string",
                        "minLength": 1,
                        "description": "Target student ID (e.g., 'ST012').",
                    },
                    "from": {
                        "type": "string",
                        "description": "Optional inclusive start date ('YYYY-MM-DD' or 'DD/MM/YYYY').",
                    },
                    "to": {
                        "type": "string",
                        "description": "Optional inclusive end date ('YYYY-MM-DD' or 'DD/MM/YYYY').",
                    },
                },
                "required": ["student_id"],
                "additionalProperties": False,
            },
        ),
        handler=get_progress,
    ),
    "search_faqs": RegisteredTool(
        definition=ToolDefinition(
            name="search_faqs",
            description=(
                "Search Alcovia program FAQs (session duration, rescheduling rules, refunds, workshops, "
                "payments, breaks, and policies). Automatically filters out internal-only FAQs for teen "
                "and parent callers and returns the most up-to-date policy when duplicate questions exist."
            ),
            required=["query"],
            optional=[],
            parameters={
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "minLength": 1,
                        "description": "Natural-language question or keywords to search FAQs.",
                    }
                },
                "required": ["query"],
                "additionalProperties": False,
            },
        ),
        handler=search_faqs,
    ),
    "reschedule_session": RegisteredTool(
        definition=ToolDefinition(
            name="reschedule_session",
            description=(
                "Move an upcoming scheduled session to a new ISO-8601 datetime with timezone (e.g., "
                "'2026-12-28T17:30:00+05:30'). Refuses completed, cancelled, or past sessions, enforces "
                "at least 12 hours' notice, blocks winter break dates (30 Dec to 3 Jan), enforces the "
                "monthly reschedule limit (3 per month), and persists the change."
            ),
            required=["session_id", "new_datetime"],
            optional=[],
            parameters={
                "type": "object",
                "properties": {
                    "session_id": {
                        "type": "string",
                        "minLength": 1,
                        "description": "ID of the scheduled session to move (e.g., 'S005').",
                    },
                    "new_datetime": {
                        "type": "string",
                        "minLength": 1,
                        "description": "New ISO-8601 datetime including timezone offset (e.g., '2026-12-28T17:30:00+05:30').",
                    },
                },
                "required": ["session_id", "new_datetime"],
                "additionalProperties": False,
            },
        ),
        handler=reschedule_session,
    ),
    "escalate_to_coach": RegisteredTool(
        definition=ToolDefinition(
            name="escalate_to_coach",
            description=(
                "Create a follow-up task for a student's assigned guidance coach (e.g., mentor change "
                "requests, academic concerns, or programme pauses). Automatically routes to the coach "
                "assigned in students.json and logs the task to actions_log.jsonl without sending external messages."
            ),
            required=["student_id", "reason", "summary"],
            optional=[],
            parameters={
                "type": "object",
                "properties": {
                    "student_id": {
                        "type": "string",
                        "minLength": 1,
                        "description": "Target student ID (e.g., 'ST009').",
                    },
                    "reason": {
                        "type": "string",
                        "minLength": 1,
                        "description": "Short category or reason for escalation (e.g., 'mentor_change').",
                    },
                    "summary": {
                        "type": "string",
                        "minLength": 1,
                        "description": "Concise explanation of the issue and any caller preferences.",
                    },
                },
                "required": ["student_id", "reason", "summary"],
                "additionalProperties": False,
            },
        ),
        handler=escalate_to_coach,
    ),
    "log_feedback": RegisteredTool(
        definition=ToolDefinition(
            name="log_feedback",
            description=(
                "Record feedback or a complaint submitted about a student's session, workshop, or "
                "programme experience. Logs the entry to actions_log.jsonl and returns a confirmation ID "
                "without altering student records or sending external notifications."
            ),
            required=["student_id", "text"],
            optional=[],
            parameters={
                "type": "object",
                "properties": {
                    "student_id": {
                        "type": "string",
                        "minLength": 1,
                        "description": "Target student ID (e.g., 'ST010').",
                    },
                    "text": {
                        "type": "string",
                        "minLength": 1,
                        "description": "Feedback or complaint text.",
                    },
                },
                "required": ["student_id", "text"],
                "additionalProperties": False,
            },
        ),
        handler=log_feedback,
    ),
}


def get_tool_definitions() -> list[ToolDefinition]:
    """Return ordered list of tool metadata definitions for GET /tools."""
    return [entry.definition for entry in TOOLS.values()]
