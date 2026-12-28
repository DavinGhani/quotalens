"""Unit tests enforcing strict em-dash (U+2014) and en-dash (U+2013) sanitization."""

from __future__ import annotations

import json

from pydantic import BaseModel
import pytest

from backend.core.config import get_settings
from backend.core.sanitizer import (
    EM_DASH,
    EN_DASH,
    assert_no_forbidden_dashes,
    contains_forbidden_dash,
    sanitize_payload,
    sanitize_text,
)


class _SampleModel(BaseModel):
    title: str
    notes: list[str]


def test_sanitize_text_replaces_em_dash_and_en_dash() -> None:
    raw = f"Tahap 1 {EN_DASH} Discovery: durasi 10{EN_DASH}20 hari {EM_DASH} segera eskalasi"
    cleaned = sanitize_text(raw)

    assert EM_DASH not in cleaned
    assert EN_DASH not in cleaned
    assert not contains_forbidden_dash(cleaned)
    assert cleaned == "Tahap 1 - Discovery: durasi 10-20 hari - segera eskalasi"


def test_sanitize_text_unspaced_em_dash() -> None:
    raw = f"Risiko tinggi{EM_DASH}tindak lanjut hari ini"
    cleaned = sanitize_text(raw)
    assert cleaned == "Risiko tinggi - tindak lanjut hari ini"
    assert not contains_forbidden_dash(cleaned)


def test_sanitize_text_strict_mode_raises() -> None:
    with pytest.raises(ValueError):
        sanitize_text(f"Headline {EM_DASH} blocked", strict=True)
    with pytest.raises(ValueError):
        sanitize_text(f"Range 0{EN_DASH}100%", strict=True)
    assert sanitize_text("Clean ASCII - hyphen: 0-100%", strict=True) == "Clean ASCII - hyphen: 0-100%"


def test_sanitize_payload_nested_dicts_lists_tuples_and_models() -> None:
    payload = {
        f"header{EM_DASH}key": f"Nilai {EN_DASH} 50%",
        "nested": {
            "items": [
                {"msg": f"A {EM_DASH} B", "score": 0.82, "flag": True, "empty": None},
                (f"Tuple {EN_DASH} item", 42),
            ],
            "tags": {f"tag{EN_DASH}1", f"tag{EM_DASH}2"},
        },
        "model": _SampleModel(
            title=f"Playbook {EM_DASH} Q1",
            notes=[f"Step 1{EN_DASH}3", "Clean step"],
        ),
    }

    assert contains_forbidden_dash(payload)
    with pytest.raises(ValueError):
        assert_no_forbidden_dashes(payload)

    cleaned = sanitize_payload(payload)
    assert not contains_forbidden_dash(cleaned)
    assert_no_forbidden_dashes(cleaned)

    assert "header - key" in cleaned
    assert cleaned["header - key"] == "Nilai - 50%"
    assert cleaned["nested"]["items"][0]["msg"] == "A - B"
    assert cleaned["nested"]["items"][0]["score"] == 0.82
    assert cleaned["nested"]["items"][0]["flag"] is True
    assert cleaned["nested"]["items"][0]["empty"] is None
    assert cleaned["nested"]["items"][1] == ("Tuple - item", 42)
    assert isinstance(cleaned["model"], _SampleModel)
    assert cleaned["model"].title == "Playbook - Q1"
    assert cleaned["model"].notes == ["Step 1-3", "Clean step"]


def test_artifacts_are_free_of_forbidden_dashes() -> None:
    """Confirm bundled schema and seed JSON artifacts follow design.md typography rules."""
    settings = get_settings()
    schema = json.loads(settings.feature_schema_path.read_text(encoding="utf-8"))
    seed_deals = json.loads(settings.active_pipeline_seed_path.read_text(encoding="utf-8"))

    assert not contains_forbidden_dash(schema)
    assert not contains_forbidden_dash(seed_deals)
