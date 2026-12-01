"""Create append-only matching evaluation foundation.

Revision ID: 0004
Revises: 0003
"""

import sqlalchemy as sa
from pgvector.sqlalchemy import Vector
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "match_evaluations",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column(
            "profile_id",
            sa.Integer(),
            sa.ForeignKey("professional_profiles.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "job_id",
            sa.Integer(),
            sa.ForeignKey("jobs.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("profile_fingerprint", sa.CHAR(length=64), nullable=False),
        sa.Column("job_fingerprint", sa.CHAR(length=64), nullable=False),
        sa.Column("engine_version", sa.String(length=64), nullable=False),
        sa.Column("config_version", sa.String(length=64), nullable=False),
        sa.Column("provider_id", sa.String(length=64), nullable=False),
        sa.Column("provider_version", sa.String(length=64), nullable=False),
        sa.Column("vector_dimension", sa.SmallInteger(), nullable=False),
        sa.Column("score", sa.SmallInteger(), nullable=True),
        sa.Column("score_raw", sa.Numeric(precision=7, scale=4), nullable=True),
        sa.Column("coverage", sa.Numeric(precision=5, scale=4), nullable=True),
        sa.Column(
            "dimensions",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "mandatory_gaps",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "reasons",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column("lexical_vector", Vector(256), nullable=True),
        sa.Column("lexical_similarity", sa.Numeric(precision=6, scale=5), nullable=True),
        sa.Column("vector_warning", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint("profile_fingerprint ~ '^[0-9a-f]{64}$'", name="ck_match_profile_fp"),
        sa.CheckConstraint("job_fingerprint ~ '^[0-9a-f]{64}$'", name="ck_match_job_fp"),
        sa.CheckConstraint("score IS NULL OR score BETWEEN 0 AND 100", name="ck_match_score"),
        sa.CheckConstraint(
            "score_raw IS NULL OR score_raw BETWEEN 0 AND 100", name="ck_match_score_raw"
        ),
        sa.CheckConstraint(
            "coverage IS NULL OR coverage BETWEEN 0 AND 1", name="ck_match_coverage"
        ),
        sa.CheckConstraint(
            "lexical_similarity IS NULL OR lexical_similarity BETWEEN 0 AND 1",
            name="ck_match_similarity",
        ),
        sa.CheckConstraint(
            "lexical_vector IS NOT NULL OR lexical_similarity IS NULL",
            name="ck_match_similarity_requires_vector",
        ),
        sa.CheckConstraint("vector_dimension > 0", name="ck_match_vector_dimension"),
        sa.CheckConstraint(
            "provider_id <> 'local-feature-hash-v1' OR vector_dimension = 256",
            name="ck_match_local_hash_dimension",
        ),
        sa.CheckConstraint("jsonb_typeof(dimensions) = 'object'", name="ck_match_dimensions_json"),
        sa.CheckConstraint(
            "jsonb_typeof(mandatory_gaps) = 'array'", name="ck_match_gaps_json"
        ),
        sa.CheckConstraint("jsonb_typeof(reasons) = 'array'", name="ck_match_reasons_json"),
        sa.CheckConstraint(
            "vector_warning IS NULL OR vector_warning = 'null'::jsonb "
            "OR jsonb_typeof(vector_warning) = 'object'",
            name="ck_match_warning_json",
        ),
        sa.UniqueConstraint(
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
    )
    op.create_index(
        "ix_match_eval_profile_created",
        "match_evaluations",
        ["profile_id", "created_at"],
    )
    op.create_index(
        "ix_match_eval_job_created",
        "match_evaluations",
        ["job_id", "created_at"],
    )


def downgrade():
    op.drop_index("ix_match_eval_job_created", table_name="match_evaluations")
    op.drop_index("ix_match_eval_profile_created", table_name="match_evaluations")
    op.drop_table("match_evaluations")
