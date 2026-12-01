"""Versioned REST adapter for deterministic matching evaluations."""

import logging
from collections.abc import Generator
from time import perf_counter
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Response
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.db.session import SessionLocal
from app.modules.matching.contracts import (
    InsufficientCriteriaError,
    MatchingError,
    MatchNotFoundError,
)
from app.modules.matching.schemas import EvaluationRequest, EvaluationResponse
from app.modules.matching.service import MatchingService

logger = logging.getLogger("jobmatch.matching")

ADVISORY_DESCRIPTION = (
    "Matching scores are advisory only. This operation does not submit or guarantee "
    "a job application."
)

router = APIRouter(
    prefix="/api/v1/matches/evaluations",
    tags=["matching"],
)


def get_matching_session() -> Generator[Session, None, None]:
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()


MatchingSession = Annotated[Session, Depends(get_matching_session)]
EvaluationId = Annotated[int, Path(gt=0)]


def _safe_rollback(session: Session) -> None:
    try:
        session.rollback()
    except SQLAlchemyError:
        # The request boundary still returns a sanitized response if rollback itself fails.
        pass


def _log_operation(
    operation: str,
    outcome_code: str,
    started_at: float,
    payload: dict[str, Any] | None = None,
) -> None:
    metadata: dict[str, Any] = {
        "operation": operation,
        "outcome_code": outcome_code,
        "duration_ms": round((perf_counter() - started_at) * 1000, 3),
    }
    if payload is not None:
        for field in (
            "id",
            "profile_id",
            "job_id",
            "engine_version",
            "config_version",
            "freshness",
        ):
            if field in payload:
                metadata["evaluation_id" if field == "id" else field] = payload[field]
    logger.info("matching_operation", extra=metadata)


def _raise_safe_error(
    operation: str,
    error: Exception,
    session: Session,
    started_at: float,
) -> None:
    _safe_rollback(session)
    if isinstance(error, MatchNotFoundError):
        _log_operation(operation, error.code, started_at)
        raise HTTPException(
            status_code=404,
            detail={"code": error.code, "message": "Matching resource not found."},
        ) from error
    if isinstance(error, InsufficientCriteriaError):
        _log_operation(operation, error.code, started_at)
        raise HTTPException(
            status_code=422,
            detail={
                "code": error.code,
                "message": "Job criteria are insufficient for matching.",
            },
        ) from error
    if isinstance(error, MatchingError):
        _log_operation(operation, error.code, started_at)
        raise HTTPException(
            status_code=422,
            detail={"code": error.code, "message": "Matching request could not be evaluated."},
        ) from error
    _log_operation(operation, "persistence_unavailable", started_at)
    raise HTTPException(
        status_code=503,
        detail={
            "code": "persistence_unavailable",
            "message": "Matching persistence is temporarily unavailable.",
        },
    ) from error


@router.post(
    "",
    response_model=EvaluationResponse,
    status_code=201,
    description=ADVISORY_DESCRIPTION,
    responses={200: {"model": EvaluationResponse, "description": "Existing identity reused."}},
)
def evaluate_match(
    payload: EvaluationRequest,
    response: Response,
    session: MatchingSession,
) -> dict[str, Any]:
    started_at = perf_counter()
    try:
        result = MatchingService(session).evaluate(payload.profile_id, payload.job_id)
        session.commit()
    except (MatchingError, SQLAlchemyError) as error:
        _raise_safe_error("evaluate", error, session, started_at)
    response.status_code = 200 if result["reused"] else 201
    _log_operation("evaluate", "reused" if result["reused"] else "created", started_at, result)
    return result


@router.get(
    "/{evaluation_id}",
    response_model=EvaluationResponse,
    description=ADVISORY_DESCRIPTION,
)
def get_match(
    evaluation_id: EvaluationId,
    session: MatchingSession,
) -> dict[str, Any]:
    started_at = perf_counter()
    try:
        result = MatchingService(session).get(evaluation_id)
    except (MatchingError, SQLAlchemyError) as error:
        _raise_safe_error("get", error, session, started_at)
    _log_operation("get", "ok", started_at, result)
    return result


@router.get(
    "",
    response_model=list[EvaluationResponse],
    description=ADVISORY_DESCRIPTION,
)
def list_matches(
    session: MatchingSession,
    profile_id: int = Query(gt=0),
    job_id: int | None = Query(default=None, gt=0),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> list[dict[str, Any]]:
    started_at = perf_counter()
    try:
        result = MatchingService(session).list(profile_id, job_id, limit, offset)
    except (MatchingError, SQLAlchemyError) as error:
        _raise_safe_error("list", error, session, started_at)
    log_payload = result[0] if result else {"profile_id": profile_id, "job_id": job_id}
    _log_operation("list", "ok", started_at, log_payload)
    return result


@router.post(
    "/{evaluation_id}/re-evaluate",
    response_model=EvaluationResponse,
    status_code=201,
    description=ADVISORY_DESCRIPTION,
    responses={200: {"model": EvaluationResponse, "description": "Current identity reused."}},
)
def re_evaluate_match(
    evaluation_id: EvaluationId,
    response: Response,
    session: MatchingSession,
) -> dict[str, Any]:
    started_at = perf_counter()
    try:
        result = MatchingService(session).re_evaluate(evaluation_id)
        session.commit()
    except (MatchingError, SQLAlchemyError) as error:
        _raise_safe_error("re_evaluate", error, session, started_at)
    response.status_code = 200 if result["reused"] else 201
    _log_operation(
        "re_evaluate", "reused" if result["reused"] else "created", started_at, result
    )
    return result
