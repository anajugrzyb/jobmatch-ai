from decimal import Decimal
from types import SimpleNamespace

from app.modules.matching.extractor import extract_evidence, normalize_literal


def _profile(**overrides):
    values = {
        "skills": "Python, Node.js",
        "experience": "2 anos de FastAPI",
        "education": "Bacharelado em Ciência da Computação",
    }
    values.update(overrides)
    return SimpleNamespace(**values)


def _job(**overrides):
    values = {"tags": "NodeJS", "description": ""}
    values.update(overrides)
    return SimpleNamespace(**values)


def test_extracts_pt_requirements_with_literal_evidence_and_partial_years():
    job = _job(
        description=(
            "Requisitos:\n"
            "- Python\n"
            "- 3 anos de FastAPI\n"
            "- Bacharelado em Ciência da Computação\n"
            "- Inglês não obrigatório"
        )
    )

    result = extract_evidence(_profile(), job).by_dimension

    assert [(item.criterion, item.status) for item in result["technical_skills"]] == [
        ("node.js", "proven"),
        ("python", "proven"),
    ]
    experience = result["experience"][0]
    assert experience.criterion == "3 anos fastapi"
    assert experience.contribution == Decimal("0.6666666666666666666666666667")
    assert experience.status == "not_proven"
    assert result["education"][0].status == "proven"
    mandatory = result["mandatory_requirements"]
    assert len(mandatory) == 3
    assert all("inglês" not in item.criterion for item in mandatory)
    assert {item.profile_field for item in mandatory} == {
        "profile.skills",
        "profile.experience",
        "profile.education",
    }


def test_extracts_english_marker_and_excludes_negated_marker():
    job = _job(
        tags="Postgres",
        description="SQL is mandatory\nGo is not required\nMust have Python",
    )

    result = extract_evidence(_profile(skills="SQL, PostgreSQL, Python"), job).by_dimension

    mandatory = result["mandatory_requirements"]
    assert [(item.criterion, item.status) for item in mandatory] == [
        ("sql", "proven"),
        ("python", "proven"),
    ]
    assert result["technical_skills"][0].criterion == "postgresql"
    assert all("go" not in item.criterion for item in mandatory)


def test_vague_experience_is_insufficient_and_does_not_invent_support():
    result = extract_evidence(
        _profile(experience="Backend development"),
        _job(description="Solid experience with distributed systems"),
    ).by_dimension

    evidence = result["experience"][0]
    assert evidence.status == "insufficient_evidence"
    assert evidence.profile_excerpt == ""


def test_numeric_experience_requires_a_named_comparable_subject():
    result = extract_evidence(
        _profile(experience="10 years"),
        _job(description="At least 3 years"),
    ).by_dimension

    assert result["experience"] == ()


def test_normalization_is_mechanical_and_preserves_technology_punctuation():
    assert normalize_literal("  NODEJS / C++ / C#  ") == "node.js / c++ / c#"
