import json
import os
import threading
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, func, select, text
from sqlalchemy.exc import DataError, IntegrityError, OperationalError, StatementError
from sqlalchemy.orm import Session, sessionmaker

from app.api.v1.match_routes import get_matching_session
from app.cli.match import main as matching_cli
from app.main import app
from app.modules.jobs.models import Job
from app.modules.matching.fingerprints import job_fingerprint, profile_fingerprint
from app.modules.matching.models import MatchEvaluation
from app.modules.matching.repository import EvaluationCreate, MatchEvaluationRepository
from app.modules.matching.service import MatchingService
from app.modules.matching.vector_provider import LocalFeatureHashProvider, VectorResult
from app.modules.profiles.models import ProfessionalProfile

TEST_DATABASE_URL = os.getenv("TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(
    not TEST_DATABASE_URL,
    reason="requires an explicit disposable test database",
)


@pytest.fixture(scope="module")
def pg_engine():
    assert TEST_DATABASE_URL is not None
    engine = create_engine(TEST_DATABASE_URL, pool_pre_ping=True)
    with engine.connect() as connection:
        database_name = connection.scalar(text("SELECT current_database()"))
        assert database_name and database_name.endswith("_test")
    yield engine
    engine.dispose()


@pytest.fixture
def persisted_pair(pg_engine):
    marker = uuid4().hex
    with Session(pg_engine) as session:
        profile = ProfessionalProfile(
            full_name="Synthetic Test Profile",
            headline="Backend engineer",
            location="",
            email=f"matching-{marker}@example.invalid",
            skills="Python SQL PostgreSQL Docker",
            experience="5 years Python backend development",
            education="Computer Science degree",
        )
        job = Job(
            title="Backend Engineer",
            company="Synthetic Test Company",
            description=(
                "Python and SQL are required. 3 years experience. "
                "Computer Science degree required."
            ),
            source="manual",
            source_id=f"week4-{marker}",
            location="Remote",
            remote=True,
            tags="Python, SQL, Docker",
        )
        session.add_all([profile, job])
        session.commit()
        profile_id, job_id = profile.id, job.id
    yield profile_id, job_id
    with Session(pg_engine) as session:
        profile = session.get(ProfessionalProfile, profile_id)
        job = session.get(Job, job_id)
        if profile is not None:
            session.delete(profile)
        if job is not None:
            session.delete(job)
        session.commit()


def evaluation_data(session: Session, profile_id: int, job_id: int) -> EvaluationCreate:
    profile = session.get(ProfessionalProfile, profile_id)
    job = session.get(Job, job_id)
    assert profile is not None and job is not None
    provider = LocalFeatureHashProvider()
    vector = provider.encode("Python SQL Docker")
    return EvaluationCreate(
        profile_id=profile_id,
        job_id=job_id,
        profile_fingerprint=profile_fingerprint(
            {
                "skills": profile.skills,
                "experience": profile.experience,
                "education": profile.education,
            }
        ),
        job_fingerprint=job_fingerprint(
            {"title": job.title, "tags": job.tags, "description": job.description or ""}
        ),
        engine_version="rules-v1",
        config_version="rules-v1.0.0",
        provider_id=provider.provider_id,
        provider_version=provider.provider_version,
        vector_dimension=provider.dimension,
        score=80,
        score_raw=80,
        coverage=1,
        dimensions={},
        mandatory_gaps=[],
        reasons=[],
        lexical_vector=vector.vector,
        lexical_similarity=1,
    )


def test_migration_constraints_vector_and_cascade(pg_engine, persisted_pair):
    profile_id, job_id = persisted_pair
    with Session(pg_engine) as session:
        assert session.scalar(text("SELECT version_num FROM alembic_version")) == "0004"
        assert session.scalar(
            text("SELECT EXISTS (SELECT 1 FROM pg_extension WHERE extname = 'vector')")
        )
        constraint_names = set(
            session.scalars(
                text(
                    "SELECT conname FROM pg_constraint "
                    "WHERE conrelid = 'match_evaluations'::regclass"
                )
            )
        )
        assert {
            "ck_match_profile_fp",
            "ck_match_score",
            "ck_match_coverage",
            "ck_match_similarity",
            "ck_match_dimensions_json",
            "uq_match_eval_identity",
        } <= constraint_names

        created = MatchEvaluationRepository(session).create_or_reuse(
            evaluation_data(session, profile_id, job_id)
        ).evaluation
        session.commit()
        evaluation_id = created.id
        assert session.scalar(
            text("SELECT vector_dims(lexical_vector) FROM match_evaluations WHERE id = :id"),
            {"id": evaluation_id},
        ) == 256

        job = session.get(Job, job_id)
        assert job is not None
        session.delete(job)
        session.commit()
        assert session.get(MatchEvaluation, evaluation_id) is None


@pytest.mark.parametrize(
    "mutation",
    [
        {"profile_fingerprint": "not-a-sha256"},
        {"score": 101},
        {"coverage": Decimal("1.1000")},
        {"lexical_similarity": Decimal("1.1000"), "lexical_vector": [0.0] * 256},
        {"dimensions": []},
        {"mandatory_gaps": {}},
        {"reasons": {}},
        {"vector_warning": []},
        {"provider_id": "local-feature-hash-v1", "vector_dimension": 128},
        {"lexical_vector": [0.0, 1.0, 0.0]},
        {"profile_id": 2_147_483_647},
    ],
)
def test_database_rejects_invalid_matching_rows(pg_engine, persisted_pair, mutation):
    profile_id, job_id = persisted_pair
    probe = uuid4().hex
    values = {
        "profile_id": profile_id,
        "job_id": job_id,
        "profile_fingerprint": "a" * 64,
        "job_fingerprint": "b" * 64,
        "engine_version": "constraint-probe",
        "config_version": "constraint-probe",
        "provider_id": "constraint-probe",
        "provider_version": probe,
        "vector_dimension": 256,
        "score": 50,
        "score_raw": Decimal("50.0000"),
        "coverage": Decimal("0.5000"),
        "dimensions": {},
        "mandatory_gaps": [],
        "reasons": [],
        "lexical_vector": None,
        "lexical_similarity": None,
        "vector_warning": None,
    }
    values.update(mutation)
    with Session(pg_engine) as session:
        session.add(MatchEvaluation(**values))
        with pytest.raises((IntegrityError, DataError, StatementError)):
            session.commit()
        session.rollback()


def test_concurrent_identity_creates_one_reusable_row(pg_engine, persisted_pair):
    profile_id, job_id = persisted_pair
    session_factory = sessionmaker(bind=pg_engine, expire_on_commit=False)
    with session_factory() as seed_session:
        data = evaluation_data(seed_session, profile_id, job_id)

    barrier = threading.Barrier(2)
    seen_first_lookup = threading.local()

    def synchronize_first_identity_lookup(
        _connection, _cursor, statement, _parameters, _context, _executemany
    ):
        if (
            "FROM match_evaluations" in statement
            and not getattr(seen_first_lookup, "done", False)
        ):
            seen_first_lookup.done = True
            barrier.wait(timeout=10)

    event.listen(pg_engine, "after_cursor_execute", synchronize_first_identity_lookup)

    def create() -> tuple[int, bool]:
        with session_factory() as session:
            result = MatchEvaluationRepository(session).create_or_reuse(data)
            evaluation_id, reused = result.evaluation.id, result.reused
            session.commit()
            return evaluation_id, reused

    try:
        with ThreadPoolExecutor(max_workers=2) as executor:
            results = list(executor.map(lambda _index: create(), range(2)))
    finally:
        event.remove(pg_engine, "after_cursor_execute", synchronize_first_identity_lookup)

    assert len({evaluation_id for evaluation_id, _reused in results}) == 1
    assert sorted(reused for _evaluation_id, reused in results) == [False, True]
    with session_factory() as session:
        assert session.scalar(
            select(func.count()).select_from(MatchEvaluation).where(
                MatchEvaluation.profile_id == profile_id,
                MatchEvaluation.job_id == job_id,
            )
        ) == 1


def test_cli_end_to_end_uses_real_service_and_database(
    pg_engine, persisted_pair, capsys
):
    profile_id, job_id = persisted_pair
    session_factory = sessionmaker(bind=pg_engine, expire_on_commit=False)

    assert matching_cli(
        [
            "evaluate",
            "--profile-id",
            str(profile_id),
            "--job-id",
            str(job_id),
            "--format",
            "json",
        ],
        session_factory=session_factory,
    ) == 0
    evaluated = json.loads(capsys.readouterr().out)
    evaluation_id = evaluated["id"]
    assert evaluated["reused"] is False

    assert matching_cli(
        ["get", "--evaluation-id", str(evaluation_id), "--format", "json"],
        session_factory=session_factory,
    ) == 0
    assert json.loads(capsys.readouterr().out)["freshness"] == "current"

    assert matching_cli(
        ["list", "--profile-id", str(profile_id), "--format", "json"],
        session_factory=session_factory,
    ) == 0
    assert json.loads(capsys.readouterr().out)[0]["id"] == evaluation_id

    with session_factory() as session:
        profile = session.get(ProfessionalProfile, profile_id)
        assert profile is not None
        profile.skills += " Kubernetes"
        session.commit()

    assert matching_cli(
        ["re-evaluate", "--evaluation-id", str(evaluation_id), "--format", "json"],
        session_factory=session_factory,
    ) == 0
    reevaluated = json.loads(capsys.readouterr().out)
    assert reevaluated["id"] != evaluation_id
    assert reevaluated["freshness"] == "current"


def test_rest_end_to_end_uses_real_service_and_database(pg_engine, persisted_pair):
    profile_id, job_id = persisted_pair
    session_factory = sessionmaker(bind=pg_engine, expire_on_commit=False)

    def real_session():
        session = session_factory()
        try:
            yield session
        finally:
            session.close()

    app.dependency_overrides[get_matching_session] = real_session
    try:
        with TestClient(app) as client:
            created = client.post(
                "/api/v1/matches/evaluations",
                json={"profile_id": profile_id, "job_id": job_id},
            )
            assert created.status_code == 201
            evaluation_id = created.json()["id"]
            assert client.post(
                "/api/v1/matches/evaluations",
                json={"profile_id": profile_id, "job_id": job_id},
            ).status_code == 200
            assert client.get(
                "/api/v1/matches/evaluations",
                params={"profile_id": profile_id},
            ).json()[0]["id"] == evaluation_id

            with session_factory() as session:
                job = session.get(Job, job_id)
                assert job is not None
                job.tags += ", Kubernetes"
                session.commit()

            assert client.get(
                f"/api/v1/matches/evaluations/{evaluation_id}"
            ).json()["freshness"] == "stale"
            reevaluated = client.post(
                f"/api/v1/matches/evaluations/{evaluation_id}/re-evaluate"
            )
            assert reevaluated.status_code == 201
            assert reevaluated.json()["id"] != evaluation_id
            assert client.get("/api/v1/matches/evaluations/999999999").status_code == 404
    finally:
        app.dependency_overrides.pop(get_matching_session, None)


def test_rest_real_service_rolls_back_and_closes_on_422_and_503(pg_engine, persisted_pair):
    profile_id, job_id = persisted_pair
    tracked_sessions = []
    fail_next_commit = False

    class TrackingSession(Session):
        rollback_count = 0
        closed = False

        def rollback(self):
            self.rollback_count += 1
            return super().rollback()

        def commit(self):
            nonlocal fail_next_commit
            if fail_next_commit:
                fail_next_commit = False
                raise OperationalError(
                    "controlled commit failure", {}, RuntimeError("synthetic failure")
                )
            return super().commit()

        def close(self):
            self.closed = True
            return super().close()

    session_factory = sessionmaker(bind=pg_engine, class_=TrackingSession)
    with Session(pg_engine) as setup:
        insufficient = Job(
            title="Friendly teammate",
            company="Synthetic Test Company",
            description="Join our friendly team.",
            source="manual",
            source_id=f"insufficient-{uuid4().hex}",
            location="",
            remote=True,
            tags="",
        )
        setup.add(insufficient)
        setup.commit()
        insufficient_job_id = insufficient.id

    def real_session():
        session = session_factory()
        tracked_sessions.append(session)
        try:
            yield session
        finally:
            session.close()

    app.dependency_overrides[get_matching_session] = real_session
    try:
        with TestClient(app) as client:
            insufficient_response = client.post(
                "/api/v1/matches/evaluations",
                json={"profile_id": profile_id, "job_id": insufficient_job_id},
            )
            assert insufficient_response.status_code == 422
            assert insufficient_response.json()["detail"]["code"] == (
                "insufficient_job_criteria"
            )

            fail_next_commit = True
            unavailable = client.post(
                "/api/v1/matches/evaluations",
                json={"profile_id": profile_id, "job_id": job_id},
            )
            assert unavailable.status_code == 503
            assert unavailable.json()["detail"]["code"] == "persistence_unavailable"
    finally:
        app.dependency_overrides.pop(get_matching_session, None)
        with Session(pg_engine) as cleanup:
            job = cleanup.get(Job, insufficient_job_id)
            if job is not None:
                cleanup.delete(job)
                cleanup.commit()

    assert len(tracked_sessions) == 2
    assert all(session.closed for session in tracked_sessions)
    assert all(session.rollback_count == 1 for session in tracked_sessions)
    with Session(pg_engine) as session:
        assert session.scalar(
            select(func.count()).select_from(MatchEvaluation).where(
                MatchEvaluation.profile_id == profile_id,
                MatchEvaluation.job_id == job_id,
            )
        ) == 0


def test_vector_fallback_preserves_relational_score(pg_engine, persisted_pair):
    profile_id, job_id = persisted_pair

    class FailingDiagnosticProvider:
        provider_id = "local-feature-hash-v1"
        provider_version = "fallback-integration-test"
        dimension = 256

        def encode_safely(self, _text: str) -> VectorResult:
            return VectorResult(
                provider_id=self.provider_id,
                provider_version=self.provider_version,
                dimension=self.dimension,
                vector=None,
                warning={
                    "code": "vector_encoding_failed",
                    "message": "Lexical diagnostic unavailable.",
                },
            )

    with Session(pg_engine) as session:
        normal_service = MatchingService(session)
        normal = normal_service.evaluate(profile_id, job_id)
        session.commit()

        fallback_service = MatchingService(session)
        fallback_service.provider = FailingDiagnosticProvider()
        fallback = fallback_service.evaluate(profile_id, job_id)
        session.commit()

    assert fallback["score"] == normal["score"]
    assert fallback["dimensions"] == normal["dimensions"]
    assert fallback["similarity"]["value"] is None
    assert fallback["similarity"]["warning"] == {
        "code": "vector_encoding_failed",
        "message": "Lexical diagnostic unavailable.",
    }
