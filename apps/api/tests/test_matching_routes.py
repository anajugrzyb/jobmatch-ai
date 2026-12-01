import logging
from collections import deque
from typing import ClassVar

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import OperationalError

from app.api.v1 import match_routes
from app.main import app
from app.modules.matching.contracts import InsufficientCriteriaError, MatchNotFoundError

DIMENSION = {
    "state": "scored",
    "score": 75,
    "score_raw": "75.0000",
    "matched": [],
    "missing": [],
}

PAYLOAD = {
    "id": 7,
    "profile_id": 1,
    "job_id": 2,
    "score": 75,
    "score_raw": "75.0000",
    "coverage": "0.5000",
    "dimensions": {
        "technical_skills": DIMENSION,
        "experience": DIMENSION,
        "education": {**DIMENSION, "state": "not_applicable", "score": None, "score_raw": None},
        "mandatory_requirements": DIMENSION,
    },
    "mandatory_gaps": [],
    "reasons": [],
    "engine_version": "rules-v1",
    "config_version": "rules-v1.0.0",
    "similarity": {"provider": "local-feature-hash-v1", "value": 0.5, "warning": None},
    "freshness": "current",
    "reused": False,
    "created_at": "2026-11-17T00:00:00+00:00",
}


class FakeSession:
    instances: ClassVar[list["FakeSession"]] = []

    def __init__(self):
        self.commits = 0
        self.rollbacks = 0
        self.closed = False
        self.__class__.instances.append(self)

    def commit(self):
        self.commits += 1

    def rollback(self):
        self.rollbacks += 1

    def close(self):
        self.closed = True


class FakeService:
    outcomes: ClassVar[deque] = deque()
    calls: ClassVar[list[tuple[str, tuple]]] = []

    def __init__(self, session):
        self.session = session

    @classmethod
    def _result(cls, name, args):
        cls.calls.append((name, args))
        outcome = cls.outcomes.popleft() if cls.outcomes else PAYLOAD
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    def evaluate(self, profile_id, job_id):
        return self._result("evaluate", (profile_id, job_id))

    def get(self, evaluation_id):
        return self._result("get", (evaluation_id,))

    def list(self, profile_id, job_id, limit, offset):
        outcome = self._result("list", (profile_id, job_id, limit, offset))
        return outcome if isinstance(outcome, list) else [outcome]

    def re_evaluate(self, evaluation_id):
        return self._result("re_evaluate", (evaluation_id,))


@pytest.fixture(autouse=True)
def fake_adapter_dependencies(monkeypatch):
    FakeSession.instances.clear()
    FakeService.outcomes.clear()
    FakeService.calls.clear()
    monkeypatch.setattr(match_routes, "SessionLocal", FakeSession)
    monkeypatch.setattr(match_routes, "MatchingService", FakeService)


def test_evaluate_returns_201_then_200_for_reused_identity():
    FakeService.outcomes.extend([PAYLOAD, {**PAYLOAD, "reused": True}])
    client = TestClient(app)

    created = client.post(
        "/api/v1/matches/evaluations", json={"profile_id": 1, "job_id": 2}
    )
    reused = client.post(
        "/api/v1/matches/evaluations", json={"profile_id": 1, "job_id": 2}
    )

    assert created.status_code == 201
    assert created.json() == PAYLOAD
    assert reused.status_code == 200
    assert reused.json()["reused"] is True
    assert [session.commits for session in FakeSession.instances] == [1, 1]
    assert all(session.closed for session in FakeSession.instances)


def test_get_list_and_re_evaluate_delegate_with_canonical_contract():
    FakeService.outcomes.extend(
        [
            {**PAYLOAD, "freshness": "stale", "reused": True},
            [{**PAYLOAD, "reused": True}],
            {**PAYLOAD, "id": 8},
            {**PAYLOAD, "reused": True},
        ]
    )
    client = TestClient(app)

    fetched = client.get("/api/v1/matches/evaluations/7")
    listed = client.get(
        "/api/v1/matches/evaluations",
        params={"profile_id": 1, "job_id": 2, "limit": 10, "offset": 3},
    )
    changed = client.post("/api/v1/matches/evaluations/7/re-evaluate")
    reused = client.post("/api/v1/matches/evaluations/7/re-evaluate")

    assert fetched.status_code == 200
    assert fetched.json()["freshness"] == "stale"
    assert listed.status_code == 200
    assert listed.json()[0]["id"] == 7
    assert changed.status_code == 201
    assert changed.json()["id"] == 8
    assert reused.status_code == 200
    assert FakeService.calls == [
        ("get", (7,)),
        ("list", (1, 2, 10, 3)),
        ("re_evaluate", (7,)),
        ("re_evaluate", (7,)),
    ]
    assert [session.commits for session in FakeSession.instances] == [0, 0, 1, 1]
    assert all(session.closed for session in FakeSession.instances)


@pytest.mark.parametrize(
    ("error", "status", "code"),
    [
        (MatchNotFoundError("private profile text"), 404, "not_found"),
        (
            InsufficientCriteriaError("private job description"),
            422,
            "insufficient_job_criteria",
        ),
        (
            OperationalError("select private_email", {}, RuntimeError("database password")),
            503,
            "persistence_unavailable",
        ),
    ],
)
def test_domain_and_persistence_errors_are_stable_and_sanitized(error, status, code, caplog):
    FakeService.outcomes.append(error)
    caplog.set_level(logging.INFO, logger="jobmatch.matching")

    response = TestClient(app).post(
        "/api/v1/matches/evaluations", json={"profile_id": 1, "job_id": 2}
    )

    assert response.status_code == status
    assert response.json()["detail"]["code"] == code
    serialized = response.text + caplog.text
    assert "private" not in serialized
    assert "password" not in serialized
    assert "select" not in serialized.lower()
    session = FakeSession.instances[0]
    assert session.commits == 0
    assert session.rollbacks == 1
    assert session.closed is True


@pytest.mark.parametrize(
    ("method", "path", "kwargs"),
    [
        ("post", "/api/v1/matches/evaluations", {"json": {"profile_id": 0, "job_id": 2}}),
        ("get", "/api/v1/matches/evaluations", {"params": {"profile_id": 1, "limit": 101}}),
        ("get", "/api/v1/matches/evaluations", {"params": {"profile_id": 1, "offset": -1}}),
    ],
)
def test_matching_validation_errors_use_stable_payload(method, path, kwargs):
    response = getattr(TestClient(app), method)(path, **kwargs)

    assert response.status_code == 422
    assert response.json() == {
        "detail": {"code": "validation_error", "message": "Invalid matching request."}
    }
    assert FakeService.calls == []


def test_existing_route_keeps_existing_fastapi_validation_contract():
    response = TestClient(app).get("/api/v1/jobs", params={"limit": 101})

    assert response.status_code == 422
    assert isinstance(response.json()["detail"], list)


def test_logs_use_allowlisted_operational_metadata_only(caplog):
    caplog.set_level(logging.INFO, logger="jobmatch.matching")

    response = TestClient(app).post(
        "/api/v1/matches/evaluations", json={"profile_id": 1, "job_id": 2}
    )

    assert response.status_code == 201
    record = next(record for record in caplog.records if record.message == "matching_operation")
    assert record.operation == "evaluate"
    assert record.outcome_code == "created"
    assert record.evaluation_id == 7
    assert record.engine_version == "rules-v1"
    assert record.freshness == "current"
    forbidden = ("email", "resume", "description", "tags", "excerpt", "sql", "exception")
    assert not any(term in record.__dict__ for term in forbidden)


def test_openapi_documents_advisory_matching_without_application_side_effect():
    document = TestClient(app).get("/openapi.json").json()
    operations = document["paths"]["/api/v1/matches/evaluations"]
    description = operations["post"]["description"].lower()

    assert "advisory" in description
    assert "does not submit" in description
    assert "job application" in description
    assert {"200", "201"}.issubset(operations["post"]["responses"])


def test_openapi_exposes_strict_nested_matching_contract():
    document = TestClient(app).get("/openapi.json").json()
    schemas = document["components"]["schemas"]

    evaluation = schemas["EvaluationResponse"]
    assert evaluation["properties"]["dimensions"]["$ref"].endswith("/DimensionsResponse")
    assert evaluation["properties"]["mandatory_gaps"]["items"]["$ref"].endswith(
        "/EvidenceResponse"
    )
    assert schemas["DimensionsResponse"]["required"] == [
        "technical_skills",
        "experience",
        "education",
        "mandatory_requirements",
    ]
    assert schemas["DimensionResponse"]["properties"]["state"]["enum"] == [
        "scored",
        "not_applicable",
        "insufficient_evidence",
    ]
