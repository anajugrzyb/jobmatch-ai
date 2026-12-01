"""Application use cases for matching evaluations."""

from decimal import Decimal

from sqlalchemy.orm import Session

from app.modules.jobs.models import Job
from app.modules.matching.config import CONFIG_VERSION, ENGINE_VERSION
from app.modules.matching.contracts import MatchNotFoundError
from app.modules.matching.engine import calculate_score
from app.modules.matching.extractor import extract_evidence
from app.modules.matching.fingerprints import job_fingerprint, profile_fingerprint
from app.modules.matching.models import MatchEvaluation
from app.modules.matching.repository import EvaluationCreate, MatchEvaluationRepository
from app.modules.matching.vector_provider import LocalFeatureHashProvider, cosine_similarity
from app.modules.profiles.models import ProfessionalProfile


def _profile_values(profile: ProfessionalProfile) -> dict[str, object]:
    return {
        "skills": profile.skills,
        "experience": profile.experience,
        "education": profile.education,
    }


def _job_values(job: Job) -> dict[str, object]:
    return {"title": job.title, "tags": job.tags, "description": job.description or ""}


def _vector_text(values: dict[str, object], fields: tuple[str, ...]) -> str:
    return "\n".join(str(values[field] or "") for field in fields)


class MatchingService:
    def __init__(self, session: Session):
        self.session = session
        self.repository = MatchEvaluationRepository(session)
        self.provider = LocalFeatureHashProvider()

    def evaluate(self, profile_id: int, job_id: int) -> dict[str, object]:
        profile = self.session.get(ProfessionalProfile, profile_id)
        job = self.session.get(Job, job_id)
        if profile is None:
            raise MatchNotFoundError("Profile not found.")
        if job is None:
            raise MatchNotFoundError("Job not found.")
        profile_values = _profile_values(profile)
        job_values = _job_values(job)
        engine_result = calculate_score(extract_evidence(profile, job))
        profile_vector = self.provider.encode_safely(
            _vector_text(profile_values, ("skills", "experience", "education"))
        )
        job_vector = self.provider.encode_safely(
            _vector_text(job_values, ("title", "tags", "description"))
        )
        similarity = cosine_similarity(profile_vector, job_vector)
        warning = profile_vector.warning or job_vector.warning
        persisted = self.repository.create_or_reuse(
            EvaluationCreate(
                profile_id=profile_id,
                job_id=job_id,
                profile_fingerprint=profile_fingerprint(profile_values),
                job_fingerprint=job_fingerprint(job_values),
                engine_version=ENGINE_VERSION,
                config_version=CONFIG_VERSION,
                provider_id=self.provider.provider_id,
                provider_version=self.provider.provider_version,
                vector_dimension=self.provider.dimension,
                score=engine_result.score,
                score_raw=engine_result.score_raw,
                coverage=engine_result.coverage,
                dimensions=engine_result.dimensions_dict(),
                mandatory_gaps=list(engine_result.mandatory_gaps),
                reasons=list(engine_result.reasons),
                lexical_vector=job_vector.vector,
                lexical_similarity=None if similarity is None else Decimal(str(similarity)),
                vector_warning=warning,
            )
        )
        return self.serialize(
            persisted.evaluation, reused=persisted.reused, profile=profile, job=job
        )

    def get(self, evaluation_id: int) -> dict[str, object]:
        evaluation = self.repository.get(evaluation_id)
        if evaluation is None:
            raise MatchNotFoundError("Evaluation not found.")
        profile = self.session.get(ProfessionalProfile, evaluation.profile_id)
        job = self.session.get(Job, evaluation.job_id)
        return self.serialize(evaluation, reused=True, profile=profile, job=job)

    def list(
        self,
        profile_id: int,
        job_id: int | None = None,
        limit: int = 20,
        offset: int = 0,
    ) -> list[dict[str, object]]:
        profile = self.session.get(ProfessionalProfile, profile_id)
        if profile is None:
            raise MatchNotFoundError("Profile not found.")
        results = []
        for item in self.repository.list(profile_id, job_id, limit, offset):
            job = self.session.get(Job, item.job_id)
            results.append(self.serialize(item, reused=True, profile=profile, job=job))
        return results

    def re_evaluate(self, evaluation_id: int) -> dict[str, object]:
        evaluation = self.repository.get(evaluation_id)
        if evaluation is None:
            raise MatchNotFoundError("Evaluation not found.")
        return self.evaluate(evaluation.profile_id, evaluation.job_id)

    def serialize(
        self,
        evaluation: MatchEvaluation,
        *,
        reused: bool,
        profile: ProfessionalProfile | None = None,
        job: Job | None = None,
    ) -> dict[str, object]:
        freshness = "current"
        if profile is not None and job is not None:
            freshness = self.repository.freshness(
                evaluation,
                profile_fingerprint(_profile_values(profile)),
                job_fingerprint(_job_values(job)),
            )
        return {
            "id": evaluation.id,
            "profile_id": evaluation.profile_id,
            "job_id": evaluation.job_id,
            "score": evaluation.score,
            "score_raw": None if evaluation.score_raw is None else f"{evaluation.score_raw:.4f}",
            "coverage": None if evaluation.coverage is None else f"{evaluation.coverage:.4f}",
            "dimensions": evaluation.dimensions,
            "mandatory_gaps": evaluation.mandatory_gaps,
            "reasons": evaluation.reasons,
            "engine_version": evaluation.engine_version,
            "config_version": evaluation.config_version,
            "similarity": {
                "provider": evaluation.provider_id,
                "value": None
                if evaluation.lexical_similarity is None
                else float(evaluation.lexical_similarity),
                "warning": evaluation.vector_warning,
            },
            "freshness": freshness,
            "reused": reused,
            "created_at": None
            if evaluation.created_at is None
            else evaluation.created_at.isoformat(),
        }
