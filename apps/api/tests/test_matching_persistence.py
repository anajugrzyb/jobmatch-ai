from contextlib import nullcontext
from decimal import Decimal
from types import SimpleNamespace

from sqlalchemy.dialects import postgresql

from app.modules.matching.models import MatchEvaluation
from app.modules.matching.repository import EvaluationCreate, MatchEvaluationRepository

HEX_A = "a" * 64
HEX_B = "b" * 64


def _create_input(**overrides):
    values = {
        "profile_id": 1,
        "job_id": 2,
        "profile_fingerprint": HEX_A,
        "job_fingerprint": HEX_B,
        "engine_version": "rules-v1",
        "config_version": "rules-v1.0.0",
        "provider_id": "local-feature-hash-v1",
        "provider_version": "1.0.0",
        "vector_dimension": 256,
    }
    values.update(overrides)
    return EvaluationCreate(**values)


def test_model_contains_idempotency_and_range_constraints():
    constraints = {constraint.name for constraint in MatchEvaluation.__table__.constraints}

    assert "uq_match_eval_identity" in constraints
    assert "ck_match_score" in constraints
    assert "ck_match_coverage" in constraints
    assert "ck_match_local_hash_dimension" in constraints
    assert "ck_match_similarity_requires_vector" in constraints


def test_identity_statement_uses_all_versioned_identity_fields():
    compiled = str(
        MatchEvaluationRepository.identity_statement(_create_input()).compile(
            dialect=postgresql.dialect(), compile_kwargs={"literal_binds": True}
        )
    )

    for field in (
        "profile_id",
        "job_id",
        "profile_fingerprint",
        "job_fingerprint",
        "engine_version",
        "config_version",
        "provider_id",
        "provider_version",
    ):
        assert f"match_evaluations.{field}" in compiled


def test_freshness_is_derived_without_mutating_history():
    evaluation = SimpleNamespace(profile_fingerprint=HEX_A, job_fingerprint=HEX_B)

    assert MatchEvaluationRepository.freshness(evaluation, HEX_A, HEX_B) == "current"
    assert MatchEvaluationRepository.freshness(evaluation, "c" * 64, HEX_B) == "stale"
    assert evaluation.profile_fingerprint == HEX_A


def test_vector_column_has_fixed_dimension():
    vector_type = MatchEvaluation.__table__.c.lexical_vector.type

    assert vector_type.dim == 256


def test_no_full_input_snapshot_columns_are_present():
    columns = set(MatchEvaluation.__table__.c.keys())

    assert "profile_text" not in columns
    assert "job_description" not in columns
    assert {"profile_fingerprint", "job_fingerprint", "vector_warning"} <= columns


def test_similarity_is_removed_when_no_vector_is_available():
    class FakeSession:
        def scalar(self, statement):
            return None

        def begin_nested(self):
            return nullcontext()

        def add(self, value):
            self.value = value

        def flush(self):
            return None

    session = FakeSession()
    result = MatchEvaluationRepository(session).create_or_reuse(
        _create_input(lexical_vector=None, lexical_similarity=Decimal("0.75"))
    )

    assert result.reused is False
    assert result.evaluation.lexical_similarity is None
    assert result.evaluation.vector_warning == {
        "code": "vector_unavailable",
        "message": "Lexical diagnostic unavailable.",
    }


def test_vector_and_similarity_are_attached_together():
    class FakeSession:
        def scalar(self, statement):
            return None

        def begin_nested(self):
            return nullcontext()

        def add(self, value):
            self.value = value

        def flush(self):
            return None

    vector = (1.0,) + (0.0,) * 255
    result = MatchEvaluationRepository(FakeSession()).create_or_reuse(
        _create_input(lexical_vector=vector, lexical_similarity=Decimal("1.0"))
    )

    assert result.evaluation.lexical_vector == list(vector)
    assert result.evaluation.lexical_similarity == Decimal("1.0")
