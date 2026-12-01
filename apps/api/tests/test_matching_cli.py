import json

import pytest

import app.cli.match as cli
from app.modules.matching.contracts import InsufficientCriteriaError, MatchNotFoundError

PAYLOAD = {
    "id": 7,
    "profile_id": 1,
    "job_id": 2,
    "score": 75,
    "score_raw": "75.0000",
    "coverage": "0.5000",
    "dimensions": {},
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
    def __init__(self):
        self.commits = 0
        self.rollbacks = 0
        self.closed = False

    def commit(self):
        self.commits += 1

    def rollback(self):
        self.rollbacks += 1

    def close(self):
        self.closed = True


class FakeService:
    def __init__(self, session):
        self.session = session

    def evaluate(self, profile_id, job_id):
        assert (profile_id, job_id) == (1, 2)
        return PAYLOAD

    def get(self, evaluation_id):
        assert evaluation_id == 7
        return PAYLOAD

    def list(self, profile_id, job_id, limit, offset):
        assert (profile_id, job_id, limit, offset) == (1, 2, 10, 3)
        return [PAYLOAD]

    def re_evaluate(self, evaluation_id):
        assert evaluation_id == 7
        return {**PAYLOAD, "reused": True}


@pytest.mark.parametrize(
    ("argv", "expected_type", "commits"),
    [
        (["evaluate", "--profile-id", "1", "--job-id", "2", "--format", "json"], dict, 1),
        (["get", "--evaluation-id", "7", "--format", "json"], dict, 0),
        (
            [
                "list",
                "--profile-id",
                "1",
                "--job-id",
                "2",
                "--limit",
                "10",
                "--offset",
                "3",
                "--format",
                "json",
            ],
            list,
            0,
        ),
        (["re-evaluate", "--evaluation-id", "7", "--format", "json"], dict, 1),
    ],
)
def test_commands_emit_pure_json_and_close_session(
    monkeypatch, capsys, argv, expected_type, commits
):
    session = FakeSession()
    monkeypatch.setattr(cli, "MatchingService", FakeService)

    code = cli.main(argv, session_factory=lambda: session)

    captured = capsys.readouterr()
    assert code == 0
    assert isinstance(json.loads(captured.out), expected_type)
    assert captured.err == ""
    assert session.commits == commits
    assert session.closed is True


@pytest.mark.parametrize(
    ("error", "expected_code", "error_code"),
    [
        (MatchNotFoundError("Profile not found."), 3, "not_found"),
        (
            InsufficientCriteriaError("No safely evaluable job criteria were found."),
            4,
            "insufficient_job_criteria",
        ),
        (RuntimeError("database password and private text"), 5, "internal_error"),
    ],
)
def test_safe_json_errors_use_stable_exit_codes(
    monkeypatch, capsys, error, expected_code, error_code
):
    class FailingService(FakeService):
        def evaluate(self, profile_id, job_id):
            raise error

    session = FakeSession()
    monkeypatch.setattr(cli, "MatchingService", FailingService)

    code = cli.main(
        ["evaluate", "--profile-id", "1", "--job-id", "2", "--format", "json"],
        session_factory=lambda: session,
    )

    captured = capsys.readouterr()
    assert code == expected_code
    assert captured.out == ""
    assert json.loads(captured.err)["error"]["code"] == error_code
    assert "password" not in captured.err
    assert session.rollbacks == 1
    assert session.closed is True


def test_invalid_arguments_use_argparse_exit_two():
    with pytest.raises(SystemExit) as error:
        cli.main(["list", "--profile-id", "1", "--offset", "-1"])

    assert error.value.code == 2


def test_human_output_is_advisory(monkeypatch, capsys):
    monkeypatch.setattr(cli, "MatchingService", FakeService)

    assert cli.main(["get", "--evaluation-id", "7"], session_factory=FakeSession) == 0

    assert "no job application was submitted" in capsys.readouterr().out
