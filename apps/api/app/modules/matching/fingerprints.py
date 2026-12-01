import hashlib
import re
import unicodedata
from collections.abc import Mapping, Sequence

PROFILE_FINGERPRINT_FIELDS = ("skills", "experience", "education")
JOB_FINGERPRINT_FIELDS = ("title", "tags", "description")

_WHITESPACE_RE = re.compile(r"\s+")


def canonical_text(value: object | None) -> str:
    if value is None:
        return ""
    normalized = unicodedata.normalize("NFKC", str(value)).casefold()
    return _WHITESPACE_RE.sub(" ", normalized).strip()


def fingerprint_fields(values: Mapping[str, object | None], fields: Sequence[str]) -> str:
    digest = hashlib.sha256()
    for field in fields:
        name = field.encode("utf-8")
        value = canonical_text(values.get(field)).encode("utf-8")
        digest.update(len(name).to_bytes(4, "big"))
        digest.update(name)
        digest.update(len(value).to_bytes(8, "big"))
        digest.update(value)
    return digest.hexdigest()


def profile_fingerprint(values: Mapping[str, object | None]) -> str:
    return fingerprint_fields(values, PROFILE_FINGERPRINT_FIELDS)


def job_fingerprint(values: Mapping[str, object | None]) -> str:
    return fingerprint_fields(values, JOB_FINGERPRINT_FIELDS)
