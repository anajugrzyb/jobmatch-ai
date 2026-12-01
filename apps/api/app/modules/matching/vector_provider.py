import hashlib
import itertools
import math
import re
import unicodedata
from dataclasses import dataclass

PROVIDER_ID = "local-feature-hash-v1"
PROVIDER_VERSION = "1.0.0"
VECTOR_DIMENSION = 256

_WHITESPACE_RE = re.compile(r"\s+")
_TOKEN_RE = re.compile(r"[\w+#./]+", re.UNICODE)


class IncompatibleVectorError(ValueError):
    pass


@dataclass(frozen=True)
class VectorResult:
    provider_id: str
    provider_version: str
    dimension: int
    vector: tuple[float, ...] | None
    warning: dict[str, str] | None = None


def normalize_for_vector(text: str) -> str:
    normalized = unicodedata.normalize("NFKC", text).casefold()
    return _WHITESPACE_RE.sub(" ", normalized).strip()


def tokenize(text: str) -> list[str]:
    tokens: list[str] = []
    for match in _TOKEN_RE.finditer(normalize_for_vector(text)):
        token = match.group(0).strip("./")
        if token:
            tokens.append(token)
    return tokens


class LocalFeatureHashProvider:
    provider_id = PROVIDER_ID
    provider_version = PROVIDER_VERSION
    dimension = VECTOR_DIMENSION

    def encode(self, text: str) -> VectorResult:
        tokens = tokenize(text)
        features = list(tokens)
        features.extend(
            f"{left}\x1f{right}" for left, right in itertools.pairwise(tokens)
        )
        if not features:
            return VectorResult(
                provider_id=self.provider_id,
                provider_version=self.provider_version,
                dimension=self.dimension,
                vector=None,
                warning={
                    "code": "vector_empty_input",
                    "message": "Lexical diagnostic unavailable.",
                },
            )

        vector = [0.0] * self.dimension
        for feature in features:
            raw_hash = hashlib.sha256(feature.encode("utf-8")).digest()
            bucket = int.from_bytes(raw_hash[:8], "big") % self.dimension
            vector[bucket] += 1.0

        norm = math.sqrt(sum(value * value for value in vector))
        if norm:
            vector = [value / norm for value in vector]
        return VectorResult(
            provider_id=self.provider_id,
            provider_version=self.provider_version,
            dimension=self.dimension,
            vector=tuple(vector),
        )

    def encode_safely(self, text: str) -> VectorResult:
        try:
            return self.encode(text)
        except (TypeError, UnicodeError, ValueError, OverflowError):
            return VectorResult(
                provider_id=self.provider_id,
                provider_version=self.provider_version,
                dimension=self.dimension,
                vector=None,
                warning={"code": "vector_encoding_failed", "message": "Lexical diagnostic unavailable."},
            )


def cosine_similarity(left: VectorResult, right: VectorResult) -> float | None:
    if (
        left.provider_id != right.provider_id
        or left.provider_version != right.provider_version
        or left.dimension != right.dimension
    ):
        raise IncompatibleVectorError("Vector provider, version, and dimension must match.")
    if left.vector is None or right.vector is None:
        return None
    if len(left.vector) != left.dimension or len(right.vector) != right.dimension:
        raise IncompatibleVectorError("Vector length does not match declared dimension.")
    if not all(math.isfinite(value) for value in (*left.vector, *right.vector)):
        raise IncompatibleVectorError("Vector contains a non-finite value.")
    value = sum(a * b for a, b in zip(left.vector, right.vector))
    return min(1.0, max(0.0, value))
