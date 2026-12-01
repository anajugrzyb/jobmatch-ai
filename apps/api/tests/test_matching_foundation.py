import math

import pytest

from app.modules.matching.fingerprints import job_fingerprint, profile_fingerprint
from app.modules.matching.vector_provider import (
    IncompatibleVectorError,
    LocalFeatureHashProvider,
    VectorResult,
    cosine_similarity,
    tokenize,
)


def test_profile_fingerprint_is_stable_and_excludes_personal_fields():
    original = {
        "full_name": "Ana Example",
        "email": "ana@example.test",
        "skills": "Python  SQL",
        "experience": "3 years",
        "education": "Computer Science",
    }
    changed_personal_data = {
        **original,
        "full_name": "Another Name",
        "email": "other@example.test",
    }
    normalized_whitespace = {**original, "skills": "python SQL"}

    assert profile_fingerprint(original) == profile_fingerprint(changed_personal_data)
    assert profile_fingerprint(original) == profile_fingerprint(normalized_whitespace)


def test_fingerprint_changes_only_when_matching_input_changes():
    job = {
        "title": "Backend Engineer",
        "tags": "Python, PostgreSQL",
        "description": "Build local services",
        "company": "Example",
        "source_url": "https://example.test/job",
    }

    assert job_fingerprint(job) == job_fingerprint({**job, "company": "Other"})
    assert job_fingerprint(job) != job_fingerprint({**job, "tags": "Go"})


def test_local_feature_hash_is_deterministic_and_l2_normalized():
    provider = LocalFeatureHashProvider()
    first = provider.encode("Python Node.js C++")
    second = provider.encode("Python Node.js C++")

    assert first == second
    assert first.dimension == 256
    assert first.vector is not None
    assert len(first.vector) == 256
    assert math.sqrt(sum(value * value for value in first.vector)) == pytest.approx(1.0)
    assert tokenize("Python Node.js C++") == ["python", "node.js", "c++"]


def test_empty_text_degrades_without_creating_an_invalid_cosine_vector():
    result = LocalFeatureHashProvider().encode("")

    assert result.vector is None
    assert result.warning == {
        "code": "vector_empty_input",
        "message": "Lexical diagnostic unavailable.",
    }


def test_cosine_similarity_rejects_incompatible_metadata():
    provider = LocalFeatureHashProvider()
    compatible = provider.encode("python sql")
    incompatible = VectorResult("another-provider", "1", 256, compatible.vector)

    with pytest.raises(IncompatibleVectorError):
        cosine_similarity(compatible, incompatible)


def test_cosine_similarity_does_not_invent_signal_for_empty_vectors():
    provider = LocalFeatureHashProvider()

    assert cosine_similarity(provider.encode(""), provider.encode("")) is None


def test_encode_safely_returns_bounded_warning():
    class FailingProvider(LocalFeatureHashProvider):
        def encode(self, text: str) -> VectorResult:
            raise ValueError("sensitive input must not be copied")

    result = FailingProvider().encode_safely("private profile content")

    assert result.vector is None
    assert result.warning == {
        "code": "vector_encoding_failed",
        "message": "Lexical diagnostic unavailable.",
    }
    assert "private" not in str(result.warning)
