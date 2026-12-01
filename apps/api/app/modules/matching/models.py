from datetime import datetime
from decimal import Decimal
from typing import Any

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    CHAR,
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Identity,
    Index,
    Numeric,
    SmallInteger,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class MatchEvaluation(Base):
    __tablename__ = "match_evaluations"
    __table_args__ = (
        CheckConstraint("profile_fingerprint ~ '^[0-9a-f]{64}$'", name="ck_match_profile_fp"),
        CheckConstraint("job_fingerprint ~ '^[0-9a-f]{64}$'", name="ck_match_job_fp"),
        CheckConstraint("score IS NULL OR score BETWEEN 0 AND 100", name="ck_match_score"),
        CheckConstraint(
            "score_raw IS NULL OR score_raw BETWEEN 0 AND 100", name="ck_match_score_raw"
        ),
        CheckConstraint(
            "coverage IS NULL OR coverage BETWEEN 0 AND 1", name="ck_match_coverage"
        ),
        CheckConstraint(
            "lexical_similarity IS NULL OR lexical_similarity BETWEEN 0 AND 1",
            name="ck_match_similarity",
        ),
        CheckConstraint(
            "lexical_vector IS NOT NULL OR lexical_similarity IS NULL",
            name="ck_match_similarity_requires_vector",
        ),
        CheckConstraint("vector_dimension > 0", name="ck_match_vector_dimension"),
        CheckConstraint(
            "provider_id <> 'local-feature-hash-v1' OR vector_dimension = 256",
            name="ck_match_local_hash_dimension",
        ),
        CheckConstraint("jsonb_typeof(dimensions) = 'object'", name="ck_match_dimensions_json"),
        CheckConstraint("jsonb_typeof(mandatory_gaps) = 'array'", name="ck_match_gaps_json"),
        CheckConstraint("jsonb_typeof(reasons) = 'array'", name="ck_match_reasons_json"),
        CheckConstraint(
            "vector_warning IS NULL OR vector_warning = 'null'::jsonb "
            "OR jsonb_typeof(vector_warning) = 'object'",
            name="ck_match_warning_json",
        ),
        UniqueConstraint(
            "profile_id",
            "job_id",
            "profile_fingerprint",
            "job_fingerprint",
            "engine_version",
            "config_version",
            "provider_id",
            "provider_version",
            name="uq_match_eval_identity",
        ),
        Index("ix_match_eval_profile_created", "profile_id", "created_at"),
        Index("ix_match_eval_job_created", "job_id", "created_at"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    profile_id: Mapped[int] = mapped_column(
        ForeignKey("professional_profiles.id", ondelete="CASCADE"), nullable=False
    )
    job_id: Mapped[int] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False)
    profile_fingerprint: Mapped[str] = mapped_column(CHAR(64), nullable=False)
    job_fingerprint: Mapped[str] = mapped_column(CHAR(64), nullable=False)
    engine_version: Mapped[str] = mapped_column(String(64), nullable=False)
    config_version: Mapped[str] = mapped_column(String(64), nullable=False)
    provider_id: Mapped[str] = mapped_column(String(64), nullable=False)
    provider_version: Mapped[str] = mapped_column(String(64), nullable=False)
    vector_dimension: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    score: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    score_raw: Mapped[Decimal | None] = mapped_column(Numeric(7, 4), nullable=True)
    coverage: Mapped[Decimal | None] = mapped_column(Numeric(5, 4), nullable=True)
    dimensions: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, nullable=False)
    mandatory_gaps: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list, nullable=False)
    reasons: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list, nullable=False)
    lexical_vector: Mapped[list[float] | None] = mapped_column(Vector(256), nullable=True)
    lexical_similarity: Mapped[Decimal | None] = mapped_column(Numeric(6, 5), nullable=True)
    vector_warning: Mapped[dict[str, str] | None] = mapped_column(
        JSONB(none_as_null=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
