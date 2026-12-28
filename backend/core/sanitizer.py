"""Strict typography sanitizer blocking em-dash (U+2014) and en-dash (U+2013).

Enforces the copywriting standard defined in docs/design.md across all API
responses, SHAP explanations, and AI-generated text payloads.
"""

from __future__ import annotations

import re
from typing import Any

from pydantic import BaseModel

EM_DASH = "\u2014"
EN_DASH = "\u2013"
FORBIDDEN_DASHES = (EM_DASH, EN_DASH)

# Replace inline em-dash between visible tokens with a spaced standard hyphen
_INLINE_EM_DASH_RE = re.compile(r"(?<=\S)[ \t]*\u2014[ \t]*(?=\S)")


def contains_forbidden_dash(value: Any) -> bool:
    """Return True if any string inside value contains U+2014 or U+2013."""
    if isinstance(value, str):
        return EM_DASH in value or EN_DASH in value
    if isinstance(value, BaseModel):
        return contains_forbidden_dash(value.model_dump())
    if isinstance(value, dict):
        return any(
            contains_forbidden_dash(k) or contains_forbidden_dash(v)
            for k, v in value.items()
        )
    if isinstance(value, (list, tuple, set)):
        return any(contains_forbidden_dash(item) for item in value)
    return False


def assert_no_forbidden_dashes(value: Any) -> None:
    """Raise ValueError if any em-dash (U+2014) or en-dash (U+2013) is found."""
    if contains_forbidden_dash(value):
        raise ValueError(
            "Forbidden typography character detected: em-dash (U+2014) or en-dash (U+2013)."
        )


def sanitize_text(text: str, *, strict: bool = False) -> str:
    """Remove or block em-dash (U+2014) and en-dash (U+2013) from a string.

    When strict=True, raises ValueError instead of replacing.
    When strict=False (default), replaces em-dash with spaced or plain ASCII
    hyphen '-' and en-dash with ASCII hyphen '-'.
    """
    if not isinstance(text, str):
        return text
    if strict:
        assert_no_forbidden_dashes(text)
        return text
    if EM_DASH not in text and EN_DASH not in text:
        return text

    cleaned = _INLINE_EM_DASH_RE.sub(" - ", text)
    cleaned = cleaned.replace(EM_DASH, "-")
    cleaned = cleaned.replace(EN_DASH, "-")
    return cleaned


def sanitize_payload(data: Any, *, strict: bool = False) -> Any:
    """Recursively sanitize strings inside dicts, lists, tuples, sets, and models."""
    if isinstance(data, str):
        return sanitize_text(data, strict=strict)
    if isinstance(data, BaseModel):
        sanitized_dict = sanitize_payload(data.model_dump(), strict=strict)
        return type(data).model_validate(sanitized_dict)
    if isinstance(data, dict):
        return {
            (sanitize_text(k, strict=strict) if isinstance(k, str) else k): sanitize_payload(
                v, strict=strict
            )
            for k, v in data.items()
        }
    if isinstance(data, list):
        return [sanitize_payload(item, strict=strict) for item in data]
    if isinstance(data, tuple):
        return tuple(sanitize_payload(item, strict=strict) for item in data)
    if isinstance(data, set):
        return {sanitize_payload(item, strict=strict) for item in data}
    return data
