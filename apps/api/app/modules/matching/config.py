"""Versioned configuration for the deterministic matching engine."""

from types import MappingProxyType

ENGINE_VERSION = "rules-v1"
CONFIG_VERSION = "rules-v1.0.0"
EXCERPT_LIMIT = 240

MANDATORY_MARKERS = (
    "obrigatorio",
    "obrigatória",
    "obrigatório",
    "necessario",
    "necessária",
    "necessário",
    "requisito",
    "must",
    "required",
    "mandatory",
)
NEGATED_MANDATORY_MARKERS = (
    "nao obrigatorio",
    "não obrigatório",
    "nao obrigatória",
    "não obrigatória",
    "not required",
    "not mandatory",
    "optional",
    "opcional",
)

# Only spelling equivalences are allowed. These are not semantic skill aliases.
ORTHOGRAPHIC_ALIASES = MappingProxyType(
    {
        "nodejs": "node.js",
        "node js": "node.js",
        "postgres": "postgresql",
    }
)

REQUIREMENT_HEADINGS = (
    "requirements",
    "required qualifications",
    "qualifications",
    "requisitos",
    "qualificações",
    "qualificacoes",
)
