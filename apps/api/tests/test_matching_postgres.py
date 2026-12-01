import os

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session

from app.modules.jobs.models import Job
from app.modules.matching.fingerprints import job_fingerprint, profile_fingerprint
from app.modules.matching.repository import EvaluationCreate, MatchEvaluationRepository
from app.modules.matching.vector_provider import LocalFeatureHashProvider
from app.modules.profiles.models import ProfessionalProfile

TEST_DATABASE_URL = os.getenv("TEST_DATABASE_URL")


@pytest.mark.skipif(not TEST_DATABASE_URL, reason="requires an explicit disposable test database")
def test_postgres_pgvector_repository_smoke():
    engine = create_engine(TEST_DATABASE_URL, pool_pre_ping=True)
    with engine.connect() as connection, connection.begin() as transaction:
        session = Session(bind=connection)
        database_name = session.scalar(text("SELECT current_database()"))
        assert database_name and database_name.endswith("_test")

        profile = ProfessionalProfile(
            full_name="Test Profile",
            headline="Local fixture",
            location="",
            email="test@example.invalid",
            skills="Python SQL",
            experience="3 years Python",
            education="Computer Science",
        )
        job = Job(
            title="Backend Engineer",
            company="Test Company",
            description="Python and SQL are required",
            source="manual",
            source_id="story-4-2-smoke",
            location="",
            remote=True,
            tags="Python, SQL",
        )
        session.add_all([profile, job])
        session.flush()

        provider = LocalFeatureHashProvider()
        vector = provider.encode("Python SQL")
        data = EvaluationCreate(
            profile_id=profile.id,
            job_id=job.id,
            profile_fingerprint=profile_fingerprint(profile.__dict__),
            job_fingerprint=job_fingerprint(job.__dict__),
            engine_version="rules-v1",
            config_version="rules-v1.0.0",
            provider_id=vector.provider_id,
            provider_version=vector.provider_version,
            vector_dimension=vector.dimension,
            lexical_vector=vector.vector,
        )
        repository = MatchEvaluationRepository(session)
        created = repository.create_or_reuse(data)
        reused = repository.create_or_reuse(data)
        session.flush()

        assert created.reused is False
        assert reused.reused is True
        assert reused.evaluation.id == created.evaluation.id
        assert repository.freshness(created.evaluation, data.profile_fingerprint, data.job_fingerprint) == "current"
        assert repository.freshness(created.evaluation, "c" * 64, data.job_fingerprint) == "stale"

        diagnostic = repository.lexical_similarity(
            created.evaluation.id,
            vector.vector,
            provider_id=vector.provider_id,
            provider_version=vector.provider_version,
            dimension=vector.dimension,
        )
        assert diagnostic.warning is None
        assert diagnostic.value == pytest.approx(1.0)

        transaction.rollback()
    engine.dispose()
