"""Service implementation for the search_faqs tool."""

from __future__ import annotations

import re
from datetime import date
from typing import Any

from app.config import normalize_name, parse_flexible_date
from app.schemas import FaqResultView, SearchFaqsArgs
from app.security.permissions import PermissionChecker
from app.services import ToolServiceError, parse_tool_args
from app.storage.json_store import JsonStore

_STOPWORDS: frozenset[str] = frozenset(
    {
        "a",
        "an",
        "and",
        "are",
        "be",
        "can",
        "do",
        "does",
        "for",
        "get",
        "how",
        "i",
        "in",
        "is",
        "it",
        "my",
        "of",
        "on",
        "or",
        "the",
        "there",
        "to",
        "we",
        "what",
        "when",
        "where",
        "who",
        "with",
    }
)


def _tokenize(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", text.lower())


def _stem(token: str) -> str:
    for suffix in ("ing", "ed", "es", "s"):
        if len(token) > len(suffix) + 3 and token.endswith(suffix):
            return token[: -len(suffix)]
    return token


def _deduplicate_by_latest(faqs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Resolve conflicting duplicate FAQ questions by keeping the newest updated_at."""
    latest_by_question: dict[str, tuple[date, dict[str, Any]]] = {}
    for faq in faqs:
        norm_q = normalize_name(faq["question"]).lower()
        updated = parse_flexible_date(faq["updated_at"])
        existing = latest_by_question.get(norm_q)
        if existing is None or updated > existing[0]:
            latest_by_question[norm_q] = (updated, faq)
    return [pair[1] for pair in latest_by_question.values()]


def search_faqs(
    store: JsonStore,
    permissions: PermissionChecker,
    caller_id: str,
    role: str,
    raw_args: dict[str, Any],
) -> dict[str, Any]:
    """Search audience-permitted FAQs deterministically, preferring newest versions on conflicts."""
    args = parse_tool_args(SearchFaqsArgs, raw_args)
    caller = permissions.validate_caller(caller_id, role)

    norm_query = normalize_name(args.query).lower()
    if not norm_query:
        raise ToolServiceError("invalid_request", "Search query must not be empty.")

    all_tokens = _tokenize(norm_query)
    meaningful_tokens = [tok for tok in all_tokens if tok not in _STOPWORDS]
    query_tokens = meaningful_tokens or all_tokens
    if not query_tokens:
        raise ToolServiceError("invalid_request", "Search query must contain searchable terms.")
    query_stems = {_stem(tok) for tok in query_tokens}

    permitted_faqs = [
        faq
        for faq in store.load("faqs")
        if permissions.can_access_faq(caller.role, faq)
    ]
    active_faqs = _deduplicate_by_latest(permitted_faqs)

    scored: list[tuple[float, date, dict[str, Any]]] = []
    for faq in active_faqs:
        q_text = normalize_name(faq["question"]).lower()
        a_text = normalize_name(faq["answer"]).lower()
        c_text = faq.get("category", "").lower()

        q_tokens = set(_tokenize(q_text))
        a_tokens = set(_tokenize(a_text))
        c_tokens = set(_tokenize(c_text))
        q_stems = {_stem(t) for t in q_tokens}
        a_stems = {_stem(t) for t in a_tokens}
        c_stems = {_stem(t) for t in c_tokens}

        score = 0.0
        if norm_query in q_text:
            score += 10.0
        elif norm_query in a_text:
            score += 5.0

        matched_query_terms = 0
        for tok, stem in zip(query_tokens, [_stem(t) for t in query_tokens]):
            in_q = tok in q_tokens or stem in q_stems
            in_c = tok in c_tokens or stem in c_stems
            in_a = tok in a_tokens or stem in a_stems
            if in_q or in_c or in_a:
                matched_query_terms += 1
            if in_q:
                score += 3.0
            if in_c:
                score += 2.0
            if in_a:
                score += 1.0

        # Require at least one keyword/stem match or phrase match
        if score <= 0.0:
            continue

        # Bonus for matching a higher proportion of query terms
        score += (matched_query_terms / len(query_stems)) * 2.0
        updated_dt = parse_flexible_date(faq["updated_at"])
        scored.append((score, updated_dt, faq))

    scored.sort(key=lambda item: (item[0], item[1]), reverse=True)

    results = [
        FaqResultView(
            faq_id=faq["faq_id"],
            question=faq["question"],
            answer=faq["answer"],
            updated_at=faq["updated_at"],
        ).model_dump()
        for _, _, faq in scored
    ]
    return {"results": results}
