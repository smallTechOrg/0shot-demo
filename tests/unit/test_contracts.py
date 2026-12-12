"""Frozen contracts: every event round-trips through its discriminated union; bounds hold."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta, timezone
from typing import Any

import pytest
from pydantic import ValidationError

from animstudio.contracts import (
    REFINEMENT_EVENT_ADAPTER,
    STUDIO_EVENT_ADAPTER,
    AnimationDetail,
    DraftVariation,
    DraftVersion,
    DraftView,
    ErrorInfo,
    GenerationCompleted,
    GenerationCreate,
    GenerationStarted,
    RefinementCompleted,
    RefinementCreate,
    RefinementFailed,
    RefinementStatus,
    RenderIssue,
    RenderReport,
    RenderStats,
    Storyboard,
    UsageTotals,
    VariationFailed,
    VariationReady,
    VariationStatus,
    VariationStoryboard,
    VariationView,
    VersionSummary,
    iso_z,
    status_label,
    utc_now,
)

TS = datetime(2026, 12, 12, 12, 0, 0, tzinfo=UTC)
GEN = "g" * 32
VA, VB = "a" * 32, "b" * 32


def storyboard(**overrides: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "title": "Neon Reef Drift",
        "style_direction": "neon synthwave glow",
        "technique": "canvas",
        "elements": ["jellyfish", "coral", "bubbles"],
        "palette": ["#0b0221", "#ff2bd6", "#00f0ff"],
        "loop_seconds": 6.0,
        "motion_notes": "bell pulses every 1.5s",
    }
    base.update(overrides)
    return base


def report(ok: bool = True) -> RenderReport:
    issues = [] if ok else [RenderIssue(kind="page_error", message="ReferenceError: foo")]
    return RenderReport(ok=ok, issues=issues, stats=RenderStats(stdev=41.2, changed_ratio=0.08),
                        duration_ms=2710)


def view(slot: int = 0) -> VariationView:
    return VariationView(
        variation_id=VA if slot == 0 else VB, slot=slot, storyboard=Storyboard(**storyboard()),
        html="<!DOCTYPE html><html><body></body></html>", render_report=report(),
        attempts=2, flagged=False,
    )


def usage() -> UsageTotals:
    return UsageTotals(cost_usd=0.0841, prompt_tokens=9123, completion_tokens=4410, calls=3,
                       unpriced=False)


def draft_view() -> DraftView:
    return DraftView(
        variation_id=VA, generation_id=GEN, slot=0, prompt="a jellyfish",
        storyboard=Storyboard(**storyboard()), current_version=2,
        versions=[VersionSummary(number=1, flagged=False, render_ok=True, created_at=TS),
                  VersionSummary(number=2, based_on=1, instruction="faster", flagged=False,
                                 render_ok=True, created_at=TS)],
        current_html="<!DOCTYPE html><html></html>", current_render_report=report(),
        saved_animation_id=None, has_unsaved_changes=True, refining=False,
    )


STUDIO_EVENTS = [
    GenerationStarted(generation_id=GEN, prompt="a jellyfish", variation_ids=[VA, VB], ts=TS),
    VariationStatus(generation_id=GEN, variation_id=VA, slot=0, step="planning", attempt=0,
                    label="Planning…", ts=TS),
    VariationStatus(generation_id=GEN, variation_id=VB, slot=1, step="fixing", attempt=2,
                    label="Fixing (try 2)…", ts=TS),
    VariationStoryboard(generation_id=GEN, variation_id=VA, slot=0,
                        storyboard=Storyboard(**storyboard()), ts=TS),
    VariationReady(generation_id=GEN, variation_id=VA, slot=0, variation=view(0), ts=TS),
    VariationFailed(generation_id=GEN, variation_id=VB, slot=1,
                    error=ErrorInfo(code="code_failed", message="boom", hint=None), ts=TS),
    GenerationCompleted(generation_id=GEN, status="completed", ready_count=1, failed_count=1,
                        usage=None, ts=TS),
    GenerationCompleted(generation_id=GEN, status="cancelled", ready_count=0, failed_count=0,
                        usage=usage(), ts=TS),
]

REFINEMENT_EVENTS = [
    RefinementStatus(refinement_id="r1", variation_id=VA, step="refining", attempt=1,
                     label="Refining…", ts=TS),
    RefinementCompleted(refinement_id="r1", variation_id=VA,
                        version=VersionSummary(number=2, based_on=1, instruction="faster",
                                               flagged=False, render_ok=True, created_at=TS),
                        html="<!DOCTYPE html><html></html>", render_report=report(),
                        draft=draft_view(), usage=usage(), ts=TS),
    RefinementFailed(refinement_id="r1", variation_id=VA,
                     error=ErrorInfo(code="llm_unavailable", message="down", hint="retry"), ts=TS),
]


@pytest.mark.parametrize("event", STUDIO_EVENTS, ids=lambda e: f"{e.type}")
def test_every_studio_event_round_trips_through_the_discriminated_union(event: Any) -> None:
    wire = event.model_dump_json()
    assert "\n" not in wire  # one-line JSON for SSE data
    parsed = STUDIO_EVENT_ADAPTER.validate_json(wire)
    assert type(parsed) is type(event)
    assert parsed == event
    assert json.loads(wire)["ts"] == "2026-12-12T12:00:00Z"


@pytest.mark.parametrize("event", REFINEMENT_EVENTS, ids=lambda e: f"{e.type}")
def test_every_refinement_event_round_trips(event: Any) -> None:
    parsed = REFINEMENT_EVENT_ADAPTER.validate_json(event.model_dump_json())
    assert type(parsed) is type(event)
    assert parsed == event


def test_unknown_event_type_is_rejected() -> None:
    with pytest.raises(ValidationError):
        STUDIO_EVENT_ADAPTER.validate_python({"type": "variation.exploded", "ts": TS})


def test_unknown_fields_are_rejected_so_producers_cannot_drift() -> None:
    with pytest.raises(ValidationError):
        Storyboard(**storyboard(colour="red"))


def test_storyboard_accepts_the_inclusive_bounds() -> None:
    sb = Storyboard(**storyboard(
        title="x" * 60, style_direction="s" * 200, elements=["a", "b"],
        palette=["#000000", "#FFFFFF", "#abcdef", "#123456", "#654321", "#ff00ff"],
        loop_seconds=2.0, motion_notes="m" * 400,
    ))
    assert sb.loop_seconds == 2.0
    assert Storyboard(**storyboard(loop_seconds=20.0, elements=["e"] * 8)).loop_seconds == 20.0


@pytest.mark.parametrize(
    "overrides",
    [
        {"title": ""},
        {"title": "x" * 61},
        {"style_direction": ""},
        {"style_direction": "s" * 201},
        {"technique": "webgl"},
        {"elements": ["only-one"]},
        {"elements": ["e"] * 9},
        {"elements": ["ok", "x" * 81]},
        {"palette": ["#000000", "#ffffff"]},
        {"palette": ["#000000"] * 7},
        {"palette": ["#000000", "#ffffff", "red"]},
        {"palette": ["#000000", "#ffffff", "#fff"]},
        {"loop_seconds": 1.99},
        {"loop_seconds": 20.01},
        {"motion_notes": ""},
        {"motion_notes": "m" * 401},
    ],
)
def test_storyboard_rejects_out_of_bounds_values(overrides: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        Storyboard(**storyboard(**overrides))


def test_generation_prompt_is_trimmed_and_bounded() -> None:
    assert GenerationCreate(prompt="   abc   ").prompt == "abc"
    assert GenerationCreate(prompt="🌊 vagues calmes").prompt == "🌊 vagues calmes"
    for bad in ["", "  ab  ", "x" * 501]:
        with pytest.raises(ValidationError):
            GenerationCreate(prompt=bad)
    assert RefinementCreate(instruction=" ok ").instruction == "ok"
    with pytest.raises(ValidationError):
        RefinementCreate(instruction="x")


def test_variation_view_requires_exactly_slot_0_or_1_and_positive_attempts() -> None:
    data = view().model_dump()
    with pytest.raises(ValidationError):
        VariationView(**{**data, "slot": 2})
    with pytest.raises(ValidationError):
        VariationView(**{**data, "attempts": 0})


def test_generation_started_requires_two_variation_ids() -> None:
    with pytest.raises(ValidationError):
        GenerationStarted(generation_id=GEN, prompt="p", variation_ids=[VA], ts=TS)


def test_timestamps_normalise_to_utc_z() -> None:
    plus_two = datetime(2026, 12, 12, 14, 0, tzinfo=timezone(timedelta(hours=2)))
    assert iso_z(plus_two) == "2026-12-12T12:00:00Z"
    naive = datetime(2026, 12, 12, 12, 0)
    summary = VersionSummary(number=1, flagged=False, render_ok=True, created_at=naive)
    assert summary.model_dump(mode="json")["created_at"] == "2026-12-12T12:00:00Z"
    parsed = VersionSummary.model_validate_json(summary.model_dump_json())
    assert parsed.created_at == TS
    assert utc_now().tzinfo is not None


def test_animation_detail_extends_summary_with_storyboard_versions_and_report() -> None:
    detail = AnimationDetail(
        id="x" * 32, title="Neon", prompt="p", technique="svg", style_direction="flat",
        created_at=TS, updated_at=TS, current_version=1, version_count=1, flagged=False,
        play_url="/play/animations/" + "x" * 32, storyboard=Storyboard(**storyboard()),
        versions=[VersionSummary(number=1, flagged=False, render_ok=True, created_at=TS)],
        render_report=report(),
    )
    dumped = detail.model_dump(mode="json")
    assert dumped["created_at"] == "2026-12-12T12:00:00Z"
    assert AnimationDetail.model_validate(dumped) == detail


@pytest.mark.parametrize(
    ("step", "attempt", "flagged", "label"),
    [
        ("planning", 0, False, "Planning…"),
        ("coding", 1, False, "Coding…"),
        ("render_checking", 1, False, "Render-checking…"),
        ("fixing", 2, False, "Fixing (try 2)…"),
        ("refining", 1, False, "Refining…"),
        ("ready", 1, False, "Ready"),
        ("ready", 3, True, "Ready — issues detected"),
        ("failed", 1, False, "Failed"),
    ],
)
def test_status_labels_are_exact(step: str, attempt: int, flagged: bool, label: str) -> None:
    assert status_label(step, attempt, flagged=flagged) == label


def test_status_label_rejects_unknown_step() -> None:
    with pytest.raises(ValueError):
        status_label("dancing")


def test_draft_variation_current_returns_the_selected_version() -> None:
    v1 = DraftVersion(number=1, html="<html></html>", render_report=report(), attempts=1,
                      flagged=False)
    v2 = DraftVersion(number=2, based_on=1, instruction="faster", html="<html>2</html>",
                      render_report=report(False), attempts=3, flagged=True)
    draft = DraftVariation(variation_id=VA, generation_id=GEN, slot=0, prompt="p")
    assert draft.state == "pending" and draft.current() is None
    draft.versions = [v1, v2]
    draft.current_version = 1
    assert draft.current() is v1
    draft.current_version = 2
    assert draft.current() is v2
