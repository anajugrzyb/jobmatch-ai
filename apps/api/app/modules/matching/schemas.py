"""Strict HTTP schemas for the matching REST adapter."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

DimensionState = Literal["scored", "not_applicable", "insufficient_evidence"]
EvidenceStatus = Literal["proven", "not_proven", "insufficient_evidence"]


class StrictResponseModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class EvaluationRequest(BaseModel):
    profile_id: int = Field(gt=0)
    job_id: int = Field(gt=0)


class EvidenceResponse(StrictResponseModel):
    criterion: str
    source_field: str
    source_excerpt: str = Field(max_length=240)
    profile_field: str
    profile_excerpt: str = Field(max_length=240)
    status: EvidenceStatus


class DimensionResponse(StrictResponseModel):
    state: DimensionState
    score: int | None = Field(default=None, ge=0, le=100)
    score_raw: str | None
    matched: list[EvidenceResponse]
    missing: list[EvidenceResponse]


class DimensionsResponse(StrictResponseModel):
    technical_skills: DimensionResponse
    experience: DimensionResponse
    education: DimensionResponse
    mandatory_requirements: DimensionResponse


class WarningResponse(StrictResponseModel):
    code: str
    message: str


class SimilarityResponse(StrictResponseModel):
    provider: str
    value: float | None = Field(default=None, ge=0, le=1)
    warning: WarningResponse | None


class EvaluationResponse(StrictResponseModel):
    id: int = Field(gt=0)
    profile_id: int = Field(gt=0)
    job_id: int = Field(gt=0)
    score: int = Field(ge=0, le=100)
    score_raw: str | None
    coverage: str | None
    dimensions: DimensionsResponse
    mandatory_gaps: list[EvidenceResponse]
    reasons: list[EvidenceResponse]
    engine_version: str
    config_version: str
    similarity: SimilarityResponse
    freshness: Literal["current", "stale"]
    reused: bool
    created_at: str | None
