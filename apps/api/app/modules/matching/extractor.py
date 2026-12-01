"""Conservative, literal evidence extraction for rules-v1."""

import re
import unicodedata
from dataclasses import replace
from decimal import Decimal

from app.modules.matching.config import (
    EXCERPT_LIMIT,
    MANDATORY_MARKERS,
    NEGATED_MANDATORY_MARKERS,
    ORTHOGRAPHIC_ALIASES,
    REQUIREMENT_HEADINGS,
)
from app.modules.matching.contracts import DimensionName, Evidence, ExtractedEvidence

_WHITESPACE_RE = re.compile(r"\s+")
_TRIM_RE = re.compile(r"^[\s\-–—*•:;,.]+|[\s\-–—*•:;,.]+$")
_YEARS_RE = re.compile(
    r"(?P<years>\d+(?:[.,]\d+)?)\s*(?:\+\s*)?(?:anos?|years?)\b",
    re.IGNORECASE,
)
_DEGREE_RE = re.compile(
    r"\b(?:bacharel(?:ado)?|bachelor(?:'s)?|gradua(?:ção|cao)|licenciatura|"
    r"mestrado|master(?:'s)?|doutorado|phd|degree)\b",
    re.IGNORECASE,
)
_SENIORITY_RE = re.compile(r"\b(?:junior|júnior|pleno|senior|sênior)\b", re.IGNORECASE)
_VAGUE_EXPERIENCE_RE = re.compile(
    r"\b(?:solid experience|strong experience|experi[eê]ncia s[oó]lida|"
    r"experi[eê]ncia robusta)\b",
    re.IGNORECASE,
)
_EXPERIENCE_FILLERS = {
    "de",
    "do",
    "da",
    "em",
    "com",
    "of",
    "in",
    "with",
    "minimum",
    "mínimo",
    "minimo",
    "at least",
    "pelo menos",
}


def normalize_literal(value: str) -> str:
    normalized = unicodedata.normalize("NFKC", value).casefold()
    normalized = _WHITESPACE_RE.sub(" ", normalized).strip()
    for spelling, canonical in ORTHOGRAPHIC_ALIASES.items():
        normalized = re.sub(
            rf"(?<![\w+#./]){re.escape(spelling)}(?![\w+#./])", canonical, normalized
        )
    return normalized


def _excerpt(value: str) -> str:
    collapsed = _WHITESPACE_RE.sub(" ", value).strip()
    return collapsed[:EXCERPT_LIMIT]


def _contains_literal(haystack: str, needle: str) -> bool:
    return bool(
        re.search(rf"(?<![\w+#./]){re.escape(needle)}(?![\w+#./])", normalize_literal(haystack))
    )


def _evidence(
    dimension: DimensionName,
    criterion: str,
    source_field: str,
    source_excerpt: str,
    profile_field: str,
    profile_value: str,
    *,
    insufficient: bool = False,
    contribution: Decimal | None = None,
) -> Evidence:
    normalized = normalize_literal(criterion)
    proven = _contains_literal(profile_value, normalized) if normalized else False
    status = "insufficient_evidence" if insufficient else ("proven" if proven else "not_proven")
    actual_contribution = contribution if contribution is not None else Decimal(int(proven))
    if status == "insufficient_evidence":
        actual_contribution = Decimal(0)
    return Evidence(
        dimension=dimension,
        criterion=normalized,
        source_field=source_field,
        source_excerpt=_excerpt(source_excerpt),
        profile_field=profile_field,
        profile_excerpt=_excerpt(profile_value) if proven else "",
        status=status,
        contribution=actual_contribution,
    )


def _split_items(value: str) -> list[str]:
    return [
        cleaned for part in re.split(r"[,;|]", value) if (cleaned := _TRIM_RE.sub("", part).strip())
    ]


def _mandatory_line(line: str) -> bool:
    normalized = normalize_literal(line)
    if any(
        _contains_literal(normalized, normalize_literal(marker))
        for marker in NEGATED_MANDATORY_MARKERS
    ):
        return False
    return any(
        _contains_literal(normalized, normalize_literal(marker)) for marker in MANDATORY_MARKERS
    )


def _negated_mandatory_line(line: str) -> bool:
    normalized = normalize_literal(line)
    return any(
        _contains_literal(normalized, normalize_literal(marker))
        for marker in NEGATED_MANDATORY_MARKERS
    )


def _strip_mandatory_marker(line: str) -> str:
    value = normalize_literal(line)
    for marker in sorted(MANDATORY_MARKERS, key=len, reverse=True):
        value = re.sub(rf"\b{re.escape(marker)}\b\s*:?-?", "", value, count=1).strip()
    value = re.sub(r"^(?:have|ter|possuir|is|e|é)\b\s*", "", value).strip()
    value = re.sub(r"\s+\b(?:is|e|é)\b$", "", value).strip()
    return _TRIM_RE.sub("", value).strip()


def _experience_subject(line: str, years_match: re.Match[str]) -> str | None:
    before = _TRIM_RE.sub("", line[: years_match.start()]).strip()
    after = _TRIM_RE.sub("", line[years_match.end() :]).strip()
    candidates = (after, before)
    for candidate in candidates:
        normalized = normalize_literal(candidate)
        for filler in sorted(_EXPERIENCE_FILLERS, key=len, reverse=True):
            normalized = re.sub(rf"^{re.escape(filler)}\b\s*", "", normalized).strip()
        normalized = _strip_mandatory_marker(normalized)
        if normalized and not _VAGUE_EXPERIENCE_RE.fullmatch(normalized):
            return normalized
    return None


def _profile_years_for_subject(profile_experience: str, subject: str) -> Decimal | None:
    comparable: list[Decimal] = []
    for line in profile_experience.splitlines() or [profile_experience]:
        if _contains_literal(line, subject):
            comparable.extend(
                Decimal(match.group("years").replace(",", "."))
                for match in _YEARS_RE.finditer(line)
            )
    return max(comparable, default=None)


def _is_atomic_technical_item(value: str) -> bool:
    normalized = normalize_literal(value)
    return bool(normalized) and len(normalized.split()) == 1 and not normalized.isdigit()


def extract_evidence(profile: object, job: object) -> ExtractedEvidence:
    skills = str(getattr(profile, "skills", "") or "")
    experience = str(getattr(profile, "experience", "") or "")
    education = str(getattr(profile, "education", "") or "")
    description = str(getattr(job, "description", "") or "")
    tags = str(getattr(job, "tags", "") or "")
    collected: dict[DimensionName, list[Evidence]] = {
        "technical_skills": [],
        "experience": [],
        "education": [],
        "mandatory_requirements": [],
    }
    seen: dict[DimensionName, set[str]] = {name: set() for name in collected}

    def add(evidence: Evidence) -> None:
        key = evidence.criterion
        if key and key not in seen[evidence.dimension]:
            collected[evidence.dimension].append(evidence)
            seen[evidence.dimension].add(key)

    for item in _split_items(tags):
        add(_evidence("technical_skills", item, "job.tags", item, "profile.skills", skills))

    lines = [line.strip() for line in description.splitlines() if line.strip()]
    in_requirements = False
    for line in lines:
        normalized_line = normalize_literal(line)
        heading = normalized_line.rstrip(":")
        if heading in REQUIREMENT_HEADINGS:
            in_requirements = True
            continue
        if line.endswith(":") and heading not in REQUIREMENT_HEADINGS:
            in_requirements = False

        year_match = _YEARS_RE.search(line)
        degree_match = _DEGREE_RE.search(line)
        negated_mandatory = _negated_mandatory_line(line)
        mandatory = (in_requirements or _mandatory_line(line)) and not negated_mandatory
        criterion_line = _strip_mandatory_marker(line) if mandatory else _TRIM_RE.sub("", line)
        if mandatory and criterion_line:
            if year_match or _VAGUE_EXPERIENCE_RE.search(line) or _SENIORITY_RE.search(line):
                mandatory_profile_field = "profile.experience"
                mandatory_profile_value = experience
            elif degree_match:
                mandatory_profile_field = "profile.education"
                mandatory_profile_value = education
            else:
                mandatory_profile_field = "profile.skills"
                mandatory_profile_value = skills
            add(
                _evidence(
                    "mandatory_requirements",
                    criterion_line,
                    "job.description",
                    line,
                    mandatory_profile_field,
                    mandatory_profile_value,
                )
            )

        subject = _experience_subject(line, year_match) if year_match else None
        if year_match and subject:
            required = Decimal(year_match.group("years").replace(",", "."))
            present = _profile_years_for_subject(experience, subject)
            contribution = Decimal(0)
            if present is not None:
                contribution = min(present / required, Decimal(1)) if required else Decimal(0)
            evidence = _evidence(
                "experience",
                f"{year_match.group(0)} {subject}",
                "job.description",
                line,
                "profile.experience",
                experience,
                contribution=contribution,
            )
            evidence = replace(
                evidence,
                profile_excerpt=_excerpt(experience) if present is not None else "",
                status="proven" if contribution >= 1 else "not_proven",
            )
            add(evidence)
        elif _SENIORITY_RE.search(line):
            seniority_match = _SENIORITY_RE.search(line)
            assert seniority_match is not None
            term = seniority_match.group(0)
            add(
                _evidence(
                    "experience", term, "job.description", line, "profile.experience", experience
                )
            )
        elif _VAGUE_EXPERIENCE_RE.search(line):
            comparable = _contains_literal(experience, normalize_literal(line))
            add(
                _evidence(
                    "experience",
                    line,
                    "job.description",
                    line,
                    "profile.experience",
                    experience,
                    insufficient=not comparable,
                )
            )

        if degree_match:
            add(
                _evidence(
                    "education",
                    criterion_line,
                    "job.description",
                    line,
                    "profile.education",
                    education,
                )
            )

        if in_requirements and not negated_mandatory and not year_match and not degree_match:
            for item in _split_items(criterion_line):
                if _is_atomic_technical_item(item):
                    add(
                        _evidence(
                            "technical_skills",
                            item,
                            "job.description",
                            line,
                            "profile.skills",
                            skills,
                        )
                    )

    return ExtractedEvidence({name: tuple(values) for name, values in collected.items()})
