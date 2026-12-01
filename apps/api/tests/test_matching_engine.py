from decimal import Decimal

import pytest

from app.modules.matching.contracts import Evidence, ExtractedEvidence, InsufficientCriteriaError
from app.modules.matching.engine import calculate_score


def _evidence(dimension, criterion, contribution, status):
    return Evidence(
        dimension=dimension,
        criterion=criterion,
        source_field="job.tags",
        source_excerpt=criterion,
        profile_field="profile.skills",
        profile_excerpt=criterion if status == "proven" else "",
        status=status,
        contribution=Decimal(contribution),
    )


def test_score_limits_zero_and_one_hundred_are_reproducible():
    zero = calculate_score(
        ExtractedEvidence(
            {"technical_skills": (_evidence("technical_skills", "python", "0", "not_proven"),)}
        )
    )
    hundred = calculate_score(
        ExtractedEvidence(
            {"technical_skills": (_evidence("technical_skills", "python", "1", "proven"),)}
        )
    )

    assert (zero.score, zero.score_raw) == (0, Decimal("0.0000"))
    assert (hundred.score, hundred.score_raw) == (100, Decimal("100.0000"))
    assert zero.coverage == Decimal("0.2500")


def test_rounds_once_half_up_and_renormalizes_applicable_dimensions():
    result = calculate_score(
        ExtractedEvidence(
            {
                "technical_skills": (
                    _evidence("technical_skills", "python", "1", "proven"),
                    _evidence("technical_skills", "sql", "1", "proven"),
                    _evidence("technical_skills", "go", "0", "not_proven"),
                ),
                "education": (_evidence("education", "degree", "0", "not_proven"),),
            }
        )
    )

    assert result.dimensions["technical_skills"].score_raw == Decimal("66.6667")
    assert result.score_raw == Decimal("33.3334")
    assert result.score == 33
    assert result.coverage == Decimal("0.5000")
    assert result.dimensions["experience"].state == "not_applicable"


def test_partial_credit_is_preserved_and_insufficient_item_is_not_false_zero():
    result = calculate_score(
        ExtractedEvidence(
            {
                "experience": (
                    _evidence("experience", "4 years python", "0.5", "not_proven"),
                    _evidence("experience", "solid experience", "0", "insufficient_evidence"),
                )
            }
        )
    )

    assert result.score_raw == Decimal("50.0000")
    assert result.score == 50
    assert result.dimensions["experience"].state == "scored"


def test_mandatory_gaps_are_visible_without_hidden_score_cap():
    result = calculate_score(
        ExtractedEvidence(
            {
                "technical_skills": (_evidence("technical_skills", "python", "1", "proven"),),
                "mandatory_requirements": (
                    _evidence("mandatory_requirements", "sql", "0", "not_proven"),
                ),
            }
        )
    )

    assert result.score == 50
    assert result.mandatory_gaps[0]["criterion"] == "sql"


def test_empty_or_only_insufficient_criteria_rejects_false_precision():
    with pytest.raises(InsufficientCriteriaError):
        calculate_score(ExtractedEvidence())
    with pytest.raises(InsufficientCriteriaError):
        calculate_score(
            ExtractedEvidence(
                {
                    "experience": (
                        _evidence("experience", "solid experience", "0", "insufficient_evidence"),
                    )
                }
            )
        )
