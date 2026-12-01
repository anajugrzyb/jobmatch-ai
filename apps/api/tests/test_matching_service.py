from datetime import UTC, datetime
from types import SimpleNamespace

import app.modules.matching.service as service_module
from app.modules.jobs.models import Job
from app.modules.matching.repository import PersistedEvaluation
from app.modules.matching.service import MatchingService
from app.modules.matching.vector_provider import LocalFeatureHashProvider
from app.modules.profiles.models import ProfessionalProfile


class FakeSession:
    def __init__(self, profile, job):
        self.records = {
            (ProfessionalProfile, profile.id): profile,
            (Job, job.id): job,
        }

    def get(self, model, record_id):
        return self.records.get((model, record_id))


class FakeRepository:
    def __init__(self, session):
        self.session = session
        self.evaluations = []

    def create_or_reuse(self, data):
        identity = (
            data.profile_id,
            data.job_id,
            data.profile_fingerprint,
            data.job_fingerprint,
            data.engine_version,
            data.config_version,
            data.provider_id,
            data.provider_version,
        )
        for evaluation in self.evaluations:
            if evaluation.identity == identity:
                return PersistedEvaluation(evaluation, True)
        evaluation = SimpleNamespace(
            id=len(self.evaluations) + 1,
            identity=identity,
            created_at=datetime(2026, 11, 17, tzinfo=UTC),
            **data.__dict__,
        )
        self.evaluations.append(evaluation)
        return PersistedEvaluation(evaluation, False)

    def get(self, evaluation_id):
        return next((item for item in self.evaluations if item.id == evaluation_id), None)

    def list(self, profile_id, job_id, limit, offset):
        items = [
            item
            for item in reversed(self.evaluations)
            if item.profile_id == profile_id and (job_id is None or item.job_id == job_id)
        ]
        return items[offset : offset + limit]

    @staticmethod
    def freshness(evaluation, profile_fingerprint, job_fingerprint):
        if (
            evaluation.profile_fingerprint == profile_fingerprint
            and evaluation.job_fingerprint == job_fingerprint
        ):
            return "current"
        return "stale"


def _build_service(monkeypatch):
    profile = SimpleNamespace(
        id=1,
        skills="Python, SQL",
        experience="3 years of Python",
        education="Bachelor in Computer Science",
    )
    job = SimpleNamespace(
        id=2,
        title="Backend Engineer",
        tags="Python, SQL",
        description="Requirements:\nPython\n3 years of Python",
    )
    monkeypatch.setattr(service_module, "MatchEvaluationRepository", FakeRepository)
    matching = MatchingService(FakeSession(profile, job))
    return matching, profile, job


def test_evaluate_is_idempotent_and_serializes_canonical_contract(monkeypatch):
    matching, _, _ = _build_service(monkeypatch)

    first = matching.evaluate(1, 2)
    second = matching.evaluate(1, 2)

    assert first["reused"] is False
    assert second["reused"] is True
    assert first["id"] == second["id"]
    assert first["engine_version"] == "rules-v1"
    assert first["config_version"] == "rules-v1.0.0"
    assert first["freshness"] == "current"
    assert 0 <= first["score"] <= 100
    assert first["similarity"]["provider"] == "local-feature-hash-v1"


def test_freshness_list_and_re_evaluate_create_only_when_input_changes(monkeypatch):
    matching, profile, _ = _build_service(monkeypatch)
    original = matching.evaluate(1, 2)
    profile.skills = "Python"

    assert matching.get(original["id"])["freshness"] == "stale"
    assert matching.list(1)[0]["freshness"] == "stale"
    changed = matching.re_evaluate(original["id"])
    repeated = matching.re_evaluate(original["id"])
    assert changed["id"] != original["id"]
    assert changed["reused"] is False
    assert repeated["id"] == changed["id"]
    assert repeated["reused"] is True


def test_vector_fallback_does_not_change_rules_score(monkeypatch):
    class FailingProvider(LocalFeatureHashProvider):
        def encode(self, text):
            raise ValueError("private input")

    matching, _, _ = _build_service(monkeypatch)
    baseline = matching.evaluate(1, 2)
    matching.repository.evaluations.clear()
    matching.provider = FailingProvider()

    degraded = matching.evaluate(1, 2)

    assert degraded["score"] == baseline["score"]
    assert degraded["similarity"]["value"] is None
    assert degraded["similarity"]["warning"] == {
        "code": "vector_encoding_failed",
        "message": "Lexical diagnostic unavailable.",
    }
