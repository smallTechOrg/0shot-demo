"""Frozen cross-slice contracts (spec/api.md), all phases included.

Do not change shapes here without a spec update. Field names are snake_case and
timestamps serialise (JSON mode) as ISO-8601 UTC strings ending in `Z`.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from typing import Annotated, Any, Literal, Protocol, Union

from pydantic import (
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    PlainSerializer,
    StringConstraints,
    TypeAdapter,
)

# --------------------------------------------------------------------------- #
# Primitives
# --------------------------------------------------------------------------- #


def utc_now() -> datetime:
    """Timezone-aware current UTC time (the default clock everywhere)."""
    return datetime.now(UTC)


def _to_utc(value: Any) -> Any:
    if isinstance(value, str):
        value = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if isinstance(value, datetime):
        if value.tzinfo is None:
            return value.replace(tzinfo=UTC)
        return value.astimezone(UTC)
    return value


def iso_z(value: datetime) -> str:
    """Render a datetime as ISO-8601 UTC with a trailing `Z`."""
    value = _to_utc(value)
    return value.isoformat().replace("+00:00", "Z")


UtcDatetime = Annotated[
    datetime,
    BeforeValidator(_to_utc),
    PlainSerializer(iso_z, return_type=str, when_used="json"),
]

Technique = Literal["css", "canvas", "svg", "threejs"]
TECHNIQUES: tuple[str, ...] = ("css", "canvas", "svg", "threejs")
HexColor = Annotated[str, StringConstraints(pattern=r"^#[0-9a-fA-F]{6}$")]
Slot = Literal[0, 1]

RenderIssueKind = Literal[
    "console_error", "page_error", "request_failed", "blank", "static", "timeout", "invalid_html"
]
VariationStep = Literal["planning", "coding", "render_checking", "fixing", "ready", "failed"]
RefinementStep = Literal["refining", "render_checking", "fixing", "ready", "failed"]

STORYBOARD_LOOP_MIN = 2.0
STORYBOARD_LOOP_MAX = 20.0
PROMPT_MIN_CHARS = 3
PROMPT_MAX_CHARS = 500
INSTRUCTION_MIN_CHARS = 2
INSTRUCTION_MAX_CHARS = 500
MAX_HTML_BYTES = 200 * 1024


class ContractModel(BaseModel):
    """Base for wire shapes: unknown fields are rejected so producers can't drift."""

    model_config = ConfigDict(extra="forbid")


# --------------------------------------------------------------------------- #
# Shared models
# --------------------------------------------------------------------------- #


class Storyboard(ContractModel):
    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)]
    style_direction: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)
    ]
    technique: Technique
    elements: Annotated[
        list[Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]],
        Field(min_length=2, max_length=8),
    ]
    palette: Annotated[list[HexColor], Field(min_length=3, max_length=6)]
    loop_seconds: Annotated[float, Field(ge=STORYBOARD_LOOP_MIN, le=STORYBOARD_LOOP_MAX)]
    motion_notes: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=400)
    ]


class RenderIssue(ContractModel):
    kind: RenderIssueKind
    message: str


class RenderStats(ContractModel):
    stdev: float
    changed_ratio: float


class RenderReport(ContractModel):
    ok: bool
    issues: list[RenderIssue] = Field(default_factory=list)
    stats: RenderStats | None = None
    duration_ms: Annotated[int, Field(ge=0)]


class UsageTotals(ContractModel):
    cost_usd: float
    prompt_tokens: int
    completion_tokens: int
    calls: int
    unpriced: bool


class ErrorInfo(ContractModel):
    code: str
    message: str
    hint: str | None = None


class VariationView(ContractModel):
    variation_id: str
    slot: Slot
    storyboard: Storyboard
    html: str
    render_report: RenderReport
    attempts: Annotated[int, Field(ge=1)]
    flagged: bool
    current_version: Annotated[int, Field(ge=1)] = 1
    usage: UsageTotals | None = None


class VersionSummary(ContractModel):
    number: Annotated[int, Field(ge=1)]
    based_on: int | None = None
    instruction: str | None = None
    flagged: bool
    render_ok: bool
    created_at: UtcDatetime


class DraftView(ContractModel):
    variation_id: str
    generation_id: str
    slot: Slot
    prompt: str
    storyboard: Storyboard
    current_version: Annotated[int, Field(ge=1)]
    versions: list[VersionSummary]
    current_html: str
    current_render_report: RenderReport
    saved_animation_id: str | None = None
    has_unsaved_changes: bool
    refining: bool


class AnimationSummary(ContractModel):
    id: str
    title: str
    prompt: str
    technique: Technique
    style_direction: str
    created_at: UtcDatetime
    updated_at: UtcDatetime
    current_version: Annotated[int, Field(ge=1)]
    version_count: Annotated[int, Field(ge=1)]
    flagged: bool
    play_url: str


class AnimationDetail(AnimationSummary):
    storyboard: Storyboard
    versions: list[VersionSummary]
    render_report: RenderReport


class AnimationList(ContractModel):
    items: list[AnimationSummary]


class UsageSummary(ContractModel):
    total_usd: float
    prompt_tokens: int
    completion_tokens: int
    calls: int


class HealthStatus(ContractModel):
    status: Literal["ok", "degraded"]
    version: str
    db_revision: str | None
    db_at_head: bool
    llm_configured: bool


# --------------------------------------------------------------------------- #
# Request / response bodies
# --------------------------------------------------------------------------- #

PromptText = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=PROMPT_MIN_CHARS, max_length=PROMPT_MAX_CHARS),
]
InstructionText = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True, min_length=INSTRUCTION_MIN_CHARS, max_length=INSTRUCTION_MAX_CHARS
    ),
]


class GenerationCreate(ContractModel):
    prompt: PromptText


class GenerationCreated(ContractModel):
    generation_id: str
    variation_ids: Annotated[list[str], Field(min_length=2, max_length=2)]
    events_url: str


class SaveAnimationRequest(ContractModel):
    variation_id: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class RefinementCreate(ContractModel):
    instruction: InstructionText


class RefinementCreated(ContractModel):
    refinement_id: str
    events_url: str


class RestoreRequest(ContractModel):
    version: Annotated[int, Field(ge=1)]


# --------------------------------------------------------------------------- #
# Generation stream events (discriminated on "type")
# --------------------------------------------------------------------------- #


class GenerationStarted(ContractModel):
    type: Literal["generation.started"] = "generation.started"
    generation_id: str
    prompt: str
    variation_ids: Annotated[list[str], Field(min_length=2, max_length=2)]
    ts: UtcDatetime


class VariationStatus(ContractModel):
    type: Literal["variation.status"] = "variation.status"
    generation_id: str
    variation_id: str
    slot: Slot
    step: VariationStep
    attempt: Annotated[int, Field(ge=0)]
    label: str
    ts: UtcDatetime


class VariationStoryboard(ContractModel):
    type: Literal["variation.storyboard"] = "variation.storyboard"
    generation_id: str
    variation_id: str
    slot: Slot
    storyboard: Storyboard
    ts: UtcDatetime


class VariationReady(ContractModel):
    type: Literal["variation.ready"] = "variation.ready"
    generation_id: str
    variation_id: str
    slot: Slot
    variation: VariationView
    ts: UtcDatetime


class VariationFailed(ContractModel):
    type: Literal["variation.failed"] = "variation.failed"
    generation_id: str
    variation_id: str
    slot: Slot
    error: ErrorInfo
    ts: UtcDatetime


class GenerationCompleted(ContractModel):
    type: Literal["generation.completed"] = "generation.completed"
    generation_id: str
    status: Literal["completed", "cancelled"]
    ready_count: Annotated[int, Field(ge=0, le=2)]
    failed_count: Annotated[int, Field(ge=0, le=2)]
    usage: UsageTotals | None = None
    ts: UtcDatetime


StudioEvent = Annotated[
    Union[
        GenerationStarted,
        VariationStatus,
        VariationStoryboard,
        VariationReady,
        VariationFailed,
        GenerationCompleted,
    ],
    Field(discriminator="type"),
]
STUDIO_EVENT_ADAPTER: TypeAdapter[StudioEvent] = TypeAdapter(StudioEvent)


# --------------------------------------------------------------------------- #
# Refinement stream events (Phase 2)
# --------------------------------------------------------------------------- #


class RefinementStatus(ContractModel):
    type: Literal["refinement.status"] = "refinement.status"
    refinement_id: str
    variation_id: str
    step: RefinementStep
    attempt: Annotated[int, Field(ge=0)]
    label: str
    ts: UtcDatetime


class RefinementCompleted(ContractModel):
    type: Literal["refinement.completed"] = "refinement.completed"
    refinement_id: str
    variation_id: str
    version: VersionSummary
    html: str
    render_report: RenderReport
    draft: DraftView
    usage: UsageTotals | None = None
    ts: UtcDatetime


class RefinementFailed(ContractModel):
    type: Literal["refinement.failed"] = "refinement.failed"
    refinement_id: str
    variation_id: str
    error: ErrorInfo
    ts: UtcDatetime


RefinementEvent = Annotated[
    Union[RefinementStatus, RefinementCompleted, RefinementFailed],
    Field(discriminator="type"),
]
REFINEMENT_EVENT_ADAPTER: TypeAdapter[RefinementEvent] = TypeAdapter(RefinementEvent)

AnyEvent = Union[
    GenerationStarted,
    VariationStatus,
    VariationStoryboard,
    VariationReady,
    VariationFailed,
    GenerationCompleted,
    RefinementStatus,
    RefinementCompleted,
    RefinementFailed,
]

# Generation pipelines emit StudioEvents; the Phase 2 refiner emits RefinementEvents.
EventSink = Callable[[AnyEvent], Awaitable[None]]


# --------------------------------------------------------------------------- #
# Exact status labels (spec/api.md)
# --------------------------------------------------------------------------- #

LABEL_PLANNING = "Planning…"
LABEL_CODING = "Coding…"
LABEL_RENDER_CHECKING = "Render-checking…"
LABEL_FIXING = "Fixing (try {attempt})…"
LABEL_REFINING = "Refining…"
LABEL_READY = "Ready"
LABEL_READY_FLAGGED = "Ready — issues detected"
LABEL_FAILED = "Failed"


def status_label(step: str, attempt: int = 0, *, flagged: bool = False) -> str:
    """Exact human label for a variation/refinement step."""
    if step == "planning":
        return LABEL_PLANNING
    if step == "coding":
        return LABEL_CODING
    if step == "render_checking":
        return LABEL_RENDER_CHECKING
    if step == "fixing":
        return LABEL_FIXING.format(attempt=attempt)
    if step == "refining":
        return LABEL_REFINING
    if step == "ready":
        return LABEL_READY_FLAGGED if flagged else LABEL_READY
    if step == "failed":
        return LABEL_FAILED
    raise ValueError(f"unknown step: {step!r}")


# --------------------------------------------------------------------------- #
# Render checker protocol
# --------------------------------------------------------------------------- #


class RenderChecker(Protocol):
    async def check(self, html: str) -> RenderReport: ...


# --------------------------------------------------------------------------- #
# In-process shapes shared between slices (spec/data.md, spec/agent.md).
# Mutable by design (drafts change as they are refined); not wire models.
# --------------------------------------------------------------------------- #


class DraftVersion(BaseModel):
    number: Annotated[int, Field(ge=1)]
    based_on: int | None = None
    instruction: str | None = None
    html: str
    render_report: RenderReport
    attempts: Annotated[int, Field(ge=1)]
    flagged: bool
    usage: UsageTotals | None = None
    created_at: UtcDatetime = Field(default_factory=utc_now)


class DraftVariation(BaseModel):
    variation_id: str
    generation_id: str
    slot: Slot
    prompt: str
    storyboard: Storyboard | None = None
    state: Literal["pending", "ready", "failed"] = "pending"
    versions: list[DraftVersion] = Field(default_factory=list)
    current_version: int | None = None
    saved_animation_id: str | None = None
    persisted_version_numbers: set[int] = Field(default_factory=set)
    persisted_current_version: int | None = None
    refining: bool = False

    def current(self) -> DraftVersion | None:
        """The version that is currently selected, if any."""
        for version in self.versions:
            if version.number == self.current_version:
                return version
        return None


class GenerationOutcome(BaseModel):
    generation_id: str
    variations: list[VariationView] = Field(default_factory=list)
    failed: list[str] = Field(default_factory=list)


class RefinementOutcome(BaseModel):
    refinement_id: str
    variation_id: str
    version: DraftVersion | None = None
    error: ErrorInfo | None = None
