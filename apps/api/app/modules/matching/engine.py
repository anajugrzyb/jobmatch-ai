"""Deterministic rules-v1 score calculation."""

from decimal import ROUND_HALF_UP, Decimal

from app.modules.matching.contracts import (
    DimensionName,
    DimensionResult,
    EngineResult,
    ExtractedEvidence,
    InsufficientCriteriaError,
)

DIMENSIONS: tuple[DimensionName, ...] = (
    "technical_skills",
    "experience",
    "education",
    "mandatory_requirements",
)
_HUNDRED = Decimal(100)
_FOUR_PLACES = Decimal("0.0001")


def calculate_score(extracted: ExtractedEvidence) -> EngineResult:
    results: dict[DimensionName, DimensionResult] = {}
    scored_raw: list[Decimal] = []
    reasons: list[dict[str, object]] = []
    mandatory_gaps: list[dict[str, object]] = []

    for name in DIMENSIONS:
        evidence = extracted.by_dimension.get(name, ())
        if not evidence:
            results[name] = DimensionResult("not_applicable", None, None)
            continue
        evaluable = [item for item in evidence if item.status != "insufficient_evidence"]
        if not evaluable:
            missing = tuple(item.to_dict() for item in evidence)
            results[name] = DimensionResult("insufficient_evidence", None, None, (), missing)
            reasons.extend(missing)
            if name == "mandatory_requirements":
                mandatory_gaps.extend(missing)
            continue

        raw = (
            _HUNDRED * sum((item.contribution for item in evaluable), Decimal(0)) / len(evaluable)
        ).quantize(_FOUR_PLACES, rounding=ROUND_HALF_UP)
        public = int(raw.quantize(Decimal(1), rounding=ROUND_HALF_UP))
        public = min(100, max(0, public))
        matched = tuple(item.to_dict() for item in evidence if item.status == "proven")
        missing = tuple(item.to_dict() for item in evidence if item.status != "proven")
        results[name] = DimensionResult("scored", public, raw, matched, missing)
        scored_raw.append(raw)
        reasons.extend(item.to_dict() for item in evidence)
        if name == "mandatory_requirements":
            mandatory_gaps.extend(missing)

    if not scored_raw:
        raise InsufficientCriteriaError("No safely evaluable job criteria were found.")
    total_raw = (sum(scored_raw, Decimal(0)) / len(scored_raw)).quantize(
        _FOUR_PLACES, rounding=ROUND_HALF_UP
    )
    score = min(100, max(0, int(total_raw.quantize(Decimal(1), rounding=ROUND_HALF_UP))))
    coverage = (Decimal(len(scored_raw)) / Decimal(4)).quantize(_FOUR_PLACES)
    return EngineResult(
        score=score,
        score_raw=total_raw,
        coverage=coverage,
        dimensions=results,
        mandatory_gaps=tuple(mandatory_gaps),
        reasons=tuple(reasons),
    )
