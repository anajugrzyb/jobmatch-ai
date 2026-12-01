"""Immutable domain contracts shared by CLI and future adapters."""

from dataclasses import dataclass, field
from decimal import Decimal
from typing import Literal

DimensionName = Literal["technical_skills", "experience", "education", "mandatory_requirements"]
EvidenceStatus = Literal["proven", "not_proven", "insufficient_evidence"]
DimensionState = Literal["scored", "not_applicable", "insufficient_evidence"]


@dataclass(frozen=True)
class Evidence:
    dimension: DimensionName
    criterion: str
    source_field: str
    source_excerpt: str
    profile_field: str
    profile_excerpt: str
    status: EvidenceStatus
    contribution: Decimal = Decimal(0)

    def to_dict(self) -> dict[str, object]:
        return {
            "criterion": self.criterion,
            "source_field": self.source_field,
            "source_excerpt": self.source_excerpt,
            "profile_field": self.profile_field,
            "profile_excerpt": self.profile_excerpt,
            "status": self.status,
        }


@dataclass(frozen=True)
class DimensionResult:
    state: DimensionState
    score: int | None
    score_raw: Decimal | None
    matched: tuple[dict[str, object], ...] = ()
    missing: tuple[dict[str, object], ...] = ()

    def to_dict(self) -> dict[str, object]:
        return {
            "state": self.state,
            "score": self.score,
            "score_raw": None if self.score_raw is None else f"{self.score_raw:.4f}",
            "matched": list(self.matched),
            "missing": list(self.missing),
        }


@dataclass(frozen=True)
class EngineResult:
    score: int
    score_raw: Decimal
    coverage: Decimal
    dimensions: dict[DimensionName, DimensionResult]
    mandatory_gaps: tuple[dict[str, object], ...]
    reasons: tuple[dict[str, object], ...]

    def dimensions_dict(self) -> dict[str, dict[str, object]]:
        return {name: result.to_dict() for name, result in self.dimensions.items()}


@dataclass(frozen=True)
class ExtractedEvidence:
    by_dimension: dict[DimensionName, tuple[Evidence, ...]] = field(default_factory=dict)


class MatchingError(Exception):
    code = "matching_error"


class MatchNotFoundError(MatchingError):
    code = "not_found"


class InsufficientCriteriaError(MatchingError):
    code = "insufficient_job_criteria"
