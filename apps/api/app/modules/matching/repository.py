import math
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

from sqlalchemy import desc, select
from sqlalchemy.exc import DataError, IntegrityError, StatementError
from sqlalchemy.orm import Session

from app.modules.matching.models import MatchEvaluation


@dataclass(frozen=True)
class EvaluationCreate:
    profile_id: int
    job_id: int
    profile_fingerprint: str
    job_fingerprint: str
    engine_version: str
    config_version: str
    provider_id: str
    provider_version: str
    vector_dimension: int
    score: int | None = None
    score_raw: Decimal | None = None
    coverage: Decimal | None = None
    dimensions: dict[str, Any] = field(default_factory=dict)
    mandatory_gaps: list[dict[str, Any]] = field(default_factory=list)
    reasons: list[dict[str, Any]] = field(default_factory=list)
    lexical_vector: tuple[float, ...] | None = None
    lexical_similarity: Decimal | None = None
    vector_warning: dict[str, str] | None = None


@dataclass(frozen=True)
class PersistedEvaluation:
    evaluation: MatchEvaluation
    reused: bool


@dataclass(frozen=True)
class SimilarityDiagnostic:
    value: float | None
    warning: dict[str, str] | None = None


class MatchEvaluationRepository:
    def __init__(self, session: Session):
        self.session = session

    @staticmethod
    def identity_statement(data: EvaluationCreate):
        return select(MatchEvaluation).where(
            MatchEvaluation.profile_id == data.profile_id,
            MatchEvaluation.job_id == data.job_id,
            MatchEvaluation.profile_fingerprint == data.profile_fingerprint,
            MatchEvaluation.job_fingerprint == data.job_fingerprint,
            MatchEvaluation.engine_version == data.engine_version,
            MatchEvaluation.config_version == data.config_version,
            MatchEvaluation.provider_id == data.provider_id,
            MatchEvaluation.provider_version == data.provider_version,
        )

    def create_or_reuse(self, data: EvaluationCreate) -> PersistedEvaluation:
        existing = self.session.scalar(self.identity_statement(data))
        if existing is not None:
            return PersistedEvaluation(existing, reused=True)

        lexical_vector = data.lexical_vector
        lexical_similarity = data.lexical_similarity
        vector_warning = data.vector_warning
        if lexical_vector is None and lexical_similarity is not None:
            lexical_similarity = None
            vector_warning = vector_warning or {
                "code": "vector_unavailable",
                "message": "Lexical diagnostic unavailable.",
            }
        if lexical_vector is not None and (
            len(lexical_vector) != data.vector_dimension
            or not all(math.isfinite(value) for value in lexical_vector)
        ):
            lexical_vector = None
            lexical_similarity = None
            vector_warning = {
                "code": "vector_invalid",
                "message": "Lexical diagnostic unavailable.",
            }

        evaluation = MatchEvaluation(
            profile_id=data.profile_id,
            job_id=data.job_id,
            profile_fingerprint=data.profile_fingerprint,
            job_fingerprint=data.job_fingerprint,
            engine_version=data.engine_version,
            config_version=data.config_version,
            provider_id=data.provider_id,
            provider_version=data.provider_version,
            vector_dimension=data.vector_dimension,
            score=data.score,
            score_raw=data.score_raw,
            coverage=data.coverage,
            dimensions=data.dimensions,
            mandatory_gaps=data.mandatory_gaps,
            reasons=data.reasons,
            # The vector and its similarity are attached atomically in a savepoint.
            lexical_similarity=None,
            vector_warning=vector_warning,
        )
        try:
            with self.session.begin_nested():
                self.session.add(evaluation)
                self.session.flush()
        except IntegrityError:
            concurrent = self.session.scalar(self.identity_statement(data))
            if concurrent is None:
                raise
            return PersistedEvaluation(concurrent, reused=True)

        if lexical_vector is not None:
            try:
                with self.session.begin_nested():
                    evaluation.lexical_vector = list(lexical_vector)
                    evaluation.lexical_similarity = lexical_similarity
                    self.session.flush()
            except (DataError, StatementError):
                evaluation.lexical_vector = None
                evaluation.lexical_similarity = None
                evaluation.vector_warning = {
                    "code": "vector_persistence_failed",
                    "message": "Lexical diagnostic unavailable.",
                }
                self.session.flush()
        return PersistedEvaluation(evaluation, reused=False)

    def get(self, evaluation_id: int) -> MatchEvaluation | None:
        return self.session.get(MatchEvaluation, evaluation_id)

    def list(
        self,
        profile_id: int,
        job_id: int | None = None,
        limit: int = 20,
        offset: int = 0,
    ) -> list[MatchEvaluation]:
        statement = select(MatchEvaluation).where(MatchEvaluation.profile_id == profile_id)
        if job_id is not None:
            statement = statement.where(MatchEvaluation.job_id == job_id)
        statement = statement.order_by(desc(MatchEvaluation.created_at), desc(MatchEvaluation.id))
        return list(self.session.scalars(statement.limit(limit).offset(offset)))

    @staticmethod
    def freshness(
        evaluation: MatchEvaluation,
        current_profile_fingerprint: str,
        current_job_fingerprint: str,
    ) -> str:
        if (
            evaluation.profile_fingerprint == current_profile_fingerprint
            and evaluation.job_fingerprint == current_job_fingerprint
        ):
            return "current"
        return "stale"

    def lexical_similarity(
        self,
        evaluation_id: int,
        other_vector: tuple[float, ...],
        *,
        provider_id: str,
        provider_version: str,
        dimension: int,
    ) -> SimilarityDiagnostic:
        evaluation = self.session.get(MatchEvaluation, evaluation_id)
        if evaluation is None or evaluation.lexical_vector is None:
            return SimilarityDiagnostic(
                None,
                {"code": "vector_unavailable", "message": "Lexical diagnostic unavailable."},
            )
        if (
            evaluation.provider_id != provider_id
            or evaluation.provider_version != provider_version
            or evaluation.vector_dimension != dimension
            or len(other_vector) != dimension
        ):
            return SimilarityDiagnostic(
                None,
                {"code": "vector_incompatible", "message": "Lexical vectors are incompatible."},
            )
        try:
            distance = self.session.scalar(
                select(MatchEvaluation.lexical_vector.cosine_distance(list(other_vector))).where(
                    MatchEvaluation.id == evaluation_id
                )
            )
        except (DataError, StatementError):
            return SimilarityDiagnostic(
                None,
                {"code": "vector_query_failed", "message": "Lexical diagnostic unavailable."},
            )
        if distance is None:
            return SimilarityDiagnostic(None)
        return SimilarityDiagnostic(min(1.0, max(0.0, 1.0 - float(distance))))
