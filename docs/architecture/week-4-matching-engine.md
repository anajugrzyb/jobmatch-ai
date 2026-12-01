# ADR — Motor explicável de compatibilidade da Semana 4

**Status:** Accepted for story decomposition  
**Decision date:** 2026-11-11  
**Owners:** @architect (system/API), @data-engineer (physical schema review)  
**Applies to:** Story 4.1 and its implementation stories  
**Decision IDs:** W4-ADR-01 through W4-ADR-08

## 1. Context and constraints

The existing application is a local modular monolith: Next.js calls a FastAPI API,
which uses synchronous SQLAlchemy sessions and PostgreSQL 17 with the `vector`
extension already enabled. Profiles and jobs are persisted as mostly free text. The
matching feature must remain local, explainable, reproducible and inexpensive.

This ADR resolves the architecture blockers raised in
`docs/stories/4.1.validation-report.md`. It does not add product requirements. Its
defaults are deliberately conservative implementation decisions needed to make the
user's requirements executable.

### Repository evidence inspected

- `apps/api/app/main.py` and `apps/api/app/api/v1/*_routes.py`: FastAPI router and
  synchronous local database patterns.
- `apps/api/app/modules/profiles/` and `apps/api/app/modules/jobs/`: current free-text
  profile fields, normalized job fields and external-feed boundary.
- `apps/api/alembic/versions/0001_initial.py` through `0003_job_discovery.py`:
  pgvector extension and additive schema history.
- `apps/api/tests/`, `apps/web/src/app/jobs/page.tsx` and `apps/web/package.json`:
  existing validation style, accessible status pattern and missing frontend runner.
- `infra/docker-compose.yml`, `.github/workflows/ci.yml`, `docs/week-2.md` and
  `docs/week-3.md`: local-only deployment, executable quality gates and privacy
  limitations.

### Traceability

| Requirement | Architectural consequence |
|---|---|
| FR-1, FR-2 | Versioned deterministic formula with four independently visible dimensions. |
| FR-3 | Only explicit textual evidence can prove a criterion; absence is reported as `not_proven`. |
| FR-4 | Append-only evaluations, input fingerprints, stale detection and idempotent re-evaluation. |
| FR-5 | One stable result contract is shared by CLI, REST and UI. |
| FR-6 | Provider ports isolate optional similarity implementations from the scoring domain. |
| FR-7 | PostgreSQL remains the source of truth; pgvector stores local lexical vectors. |
| FR-8 | Tests are required at domain, persistence, CLI/API and UI boundaries. |
| CON-1 | Default implementation uses standard-library processing plus the open-source pgvector adapter; no paid service. |
| CON-2 | No command, route, worker or UI action may submit an application. |
| CON-3 | No matching input leaves the local process or database. |
| CON-4 | Delivery order is persistence/domain + CLI, then API/observability, then UI. |

## 2. W4-ADR-01 — Score contract

### Decision

The first engine version is `rules-v1`. It produces four dimension results:

1. `technical_skills`
2. `experience`
3. `education`
4. `mandatory_requirements`

Every dimension has a state:

- `scored`: at least one explicit job criterion was extracted;
- `not_applicable`: no explicit criterion for that dimension exists in the job;
- `insufficient_evidence`: criteria exist, but the input cannot be evaluated safely.

A `scored` dimension uses the same reproducible rule:

```text
dimension_raw = 100 * proven_criteria / extracted_criteria
```

Partial credit is allowed only for an explicit numeric experience threshold. If a job
requires `R` years and the profile explicitly states `P` comparable years, the
criterion contribution is `min(P / R, 1)`. No duration is inferred from dates or job
titles in v1. All other criteria contribute either `1` (proven) or `0` (not proven).

Each applicable dimension has a neutral base weight of 25. `not_applicable`
dimensions are excluded and their weight is proportionally redistributed across the
remaining `scored` dimensions:

```text
total_raw = sum(dimension_raw[i] * 25) / sum(25 for each scored dimension)
```

If no dimension is `scored`, evaluation fails with `insufficient_job_criteria`; a
numeric score is not fabricated. If a criterion exists and the profile contains no
supporting evidence, it is `not_proven` and contributes zero rather than becoming
`not_applicable`.

The persisted raw value uses decimal arithmetic with four decimal places. The public
score is an integer rounded once, at the end, with decimal `ROUND_HALF_UP`, and is
constrained to `0..100`. The result includes `coverage`, defined as the number of
`scored` dimensions divided by four, so a score based on sparse requirements is not
presented with false confidence.

### Rationale

The requirements do not establish that one dimension is more important than another.
Equal base weights are the least assumptive default. Renormalizing only applicable
dimensions avoids treating an unstated education or experience requirement as a
mismatch. Formula and configuration versions are persisted so future changes do not
rewrite historical meaning.

## 3. W4-ADR-02 — Mandatory requirements

### Decision

Mandatory requirements are a visible fourth dimension, not an eligibility gate and
not an additional hidden penalty or score cap. A missing mandatory item lowers that
dimension through the same proven/total ratio and is always listed individually in
`mandatory_gaps`.

Only an item inside a requirement section or sentence containing an approved explicit
marker can be classified as mandatory. Initial Portuguese/English markers are
versioned with the rule configuration, for example `obrigatório`, `necessário`,
`requisito`, `must`, `required` and `mandatory`. Negative forms such as `not required`
must be excluded. Job tags are technical criteria but are never mandatory merely
because they are tags.

The output language is `not_proven`/`não comprovado`; it must never say that the
person is ineligible unless the source text explicitly makes that statement, and v1
does not automate such a conclusion.

### Rationale

This makes the impact deterministic and visible without inventing employer policy.
It also avoids double, hidden penalties: any repeated criterion and its contribution
remain inspectable in both affected dimensions.

## 4. W4-ADR-03 — Conservative evidence extraction

### Decision

The rule engine treats job text and profile text as untrusted data. It never executes
instructions found in either input and never sends them to a model or external API.

Normalization is mechanical and versioned:

- Unicode NFKC, case folding, whitespace collapse and surrounding punctuation trim;
- preserve `+`, `#`, `.`, `/` and digits needed by terms such as `C++`, `C#` and
  `Node.js`;
- allow only an explicit spelling-equivalence table (for example `node.js` and
  `nodejs`), not semantic synonyms;
- retain the source field and a bounded source excerpt for every decision.

Extraction by dimension is deliberately narrow:

- **Technical skills:** normalized job tags and explicit technology items in
  requirement/qualification lists. They are proven only by explicit occurrences in
  `profile.skills` or, when the criterion itself is an experience statement, in
  `profile.experience`.
- **Experience:** explicit numeric year thresholds tied to a named role/skill, or
  explicit seniority terms. Vague phrases such as “solid experience” are preserved
  as requirements but become `insufficient_evidence` unless a literal comparable
  phrase exists in the profile.
- **Education:** explicit degree level and/or named field. A level or field cannot be
  inferred from employer names, titles or unrelated profile sections.
- **Mandatory:** only criteria admitted by W4-ADR-02; each criterion records its
  category and the profile field searched.

Every criterion produces structured evidence with `criterion`, `source_field`,
`source_excerpt`, `profile_field`, `profile_excerpt`, and `status` (`proven`,
`not_proven`, or `insufficient_evidence`). Full profile or job snapshots are not
copied into the explanation payload.

### Rationale

Literal, traceable rules sacrifice recall to meet the stronger requirement of not
inventing qualifications. New aliases or extractors require a new configuration
version and regression fixtures.

## 5. W4-ADR-04 — Provider boundary and pgvector

### Decision

The scoring domain depends on two ports:

```text
EvidenceExtractor.extract(profile, job) -> ExtractedCriteria
SimilarityProvider.encode(text) -> VectorResult
```

`rules-v1` uses the deterministic `EvidenceExtractor`. Vector similarity does **not**
change the v1 score and cannot prove a criterion. It is persisted as an optional,
clearly labelled `lexical_similarity` diagnostic and prepares local candidate
pre-ranking for a later story.

The default provider is `local-feature-hash-v1`:

- tokenizes the same normalized text into unigrams and adjacent bigrams;
- maps features deterministically with SHA-256 into a 256-dimension count vector;
- L2-normalizes the vector;
- performs no fitting, model download, network call or runtime code execution;
- records provider id, provider version and dimension with every vector/result.

PostgreSQL stores these values as `vector(256)` and calculates cosine distance via
pgvector. The official open-source Python `pgvector` adapter is the only new runtime
library required for typed SQLAlchemy integration; its compatible version must be
locked during implementation. The database extension remains the existing
`pgvector/pgvector:pg17` image.

If vector generation, storage or querying fails, scoring still succeeds with
`lexical_similarity: null` and a structured warning. A vector from another provider,
version or dimension must never be compared as if compatible. Future semantic/AI
providers are opt-in, disabled by default, and require a separate approval because
they may introduce model artifacts, downloads or privacy risk.

### Rationale

This uses the existing pgvector capability without adding a heavy ML runtime or
pretending that feature hashing is semantic understanding. Keeping vector similarity
out of the score preserves reproducibility and explanation fidelity.

## 6. W4-ADR-05 — Persistence, staleness and re-evaluation

### Decision

Evaluations are append-only across meaningful input or engine changes. The use case
computes canonical SHA-256 fingerprints from only matching-relevant fields:

- profile: `skills`, `experience`, `education`;
- job: `title`, `tags`, `description`;
- engine/config/provider versions are separate identity fields.

Names, email, company and source URL are excluded from matching fingerprints. The
evaluation stores foreign keys, fingerprints, total/raw score, coverage, dimension
breakdown, structured evidence/gaps, versions, vector diagnostic metadata and
timestamps. It does not duplicate full profile or job text.

The idempotency identity is:

```text
(profile_id, job_id, profile_fingerprint, job_fingerprint,
 engine_version, config_version, provider_id, provider_version)
```

Evaluating the same identity returns the existing record with `reused: true`.
Re-evaluation creates a new record only when a relevant fingerprint or version has
changed; otherwise it returns the existing record. Reads compare stored fingerprints
to current values and expose `freshness: current|stale`. Previous rows are never
silently mutated to represent new input.

The @data-engineer owns the physical schema, indexes, JSON versus normalized child
table decision, pgvector column/index details and migration rollback. The schema must
enforce these invariants:

- score range and non-negative coverage constraints;
- referential integrity to profile and job;
- uniqueness of the idempotency identity;
- provider/dimension compatibility;
- additive migration and tested downgrade;
- a documented deletion/privacy policy that does not leave orphaned personal
  evidence.

### Rationale

Append-only history provides auditability while fingerprint idempotency prevents
duplicate rows from retries. Dynamic staleness detection handles job reimports and
profile updates without triggers or background workers.

## 7. W4-ADR-06 — Shared application contract, CLI and REST

### Decision

CLI and REST are adapters over the same application use cases; neither contains
scoring rules. The canonical result has this shape (field names are stable; detailed
evidence items follow W4-ADR-03):

```json
{
  "id": "evaluation-id",
  "profile_id": 1,
  "job_id": 42,
  "score": 73,
  "score_raw": "72.5000",
  "coverage": "0.7500",
  "dimensions": {
    "technical_skills": {"state": "scored", "score": 80, "matched": [], "missing": []},
    "experience": {"state": "scored", "score": 50, "matched": [], "missing": []},
    "education": {"state": "not_applicable", "score": null, "matched": [], "missing": []},
    "mandatory_requirements": {"state": "scored", "score": 88, "matched": [], "missing": []}
  },
  "mandatory_gaps": [],
  "reasons": [],
  "engine_version": "rules-v1",
  "config_version": "rules-v1.0.0",
  "similarity": {"provider": "local-feature-hash-v1", "value": 0.0, "warning": null},
  "freshness": "current",
  "reused": false,
  "created_at": "ISO-8601"
}
```

### CLI (delivered first)

```text
python -m app.cli.match evaluate --profile-id 1 --job-id 42 --format json
python -m app.cli.match get --evaluation-id <id> --format json
python -m app.cli.match list --profile-id 1 [--job-id 42] [--limit 20] [--offset 0]
python -m app.cli.match re-evaluate --evaluation-id <id> --format json
```

Human-readable output may be the default, but `--format json` must emit only the
canonical structured result. Exit codes are stable: `0` success, `2` invalid
arguments, `3` profile/job/evaluation not found, `4` insufficient criteria/evidence,
and `5` persistence/internal failure. Error output includes a stable code and safe
message, never raw profile/job text or a database traceback.

### REST (after CLI)

| Method and path | Behavior |
|---|---|
| `POST /api/v1/matches/evaluations` | Body `{profile_id, job_id}`; `201` for a new row, `200` with `reused:true` for the same identity. |
| `GET /api/v1/matches/evaluations/{id}` | Returns the canonical result plus current freshness. |
| `GET /api/v1/matches/evaluations` | Requires `profile_id`; optional `job_id`, `limit` (1–100), `offset`; newest first. |
| `POST /api/v1/matches/evaluations/{id}/re-evaluate` | `201` if inputs/version changed; otherwise `200` with `reused:true`. |

The API accepts identifiers, not raw profile/job documents. Errors use a stable
`{"detail":{"code":"...","message":"..."}}` payload: `404` for missing records,
`422` for insufficient/invalid evaluable data, and `503` for unavailable persistence.
No route imports jobs, contacts a provider or submits an application as a side effect.

## 8. W4-ADR-07 — Delivery decomposition

### Decision

Story 4.1 remains an umbrella Draft and must be replaced or supplemented by focused
stories created by @sm and validated individually by @po:

1. **4.2 — Persistence and local-vector foundation (3–5 points):** @data-engineer
   physical design, additive migration, repositories, feature-hash provider and
   pgvector integration/fallback tests. No API or UI.
2. **4.3 — Deterministic engine and CLI (5 points):** extraction, `rules-v1`, evidence,
   gaps, application use cases, CLI commands, idempotency and automated domain/CLI
   tests. This is the first user-operable increment.
3. **4.4 — REST and operational visibility (3 points):** versioned endpoints, error
   mapping, freshness/list queries, structured logging without personal content and
   API tests.
4. **4.5 — Explainable jobs UI (3–5 points):** explicit evaluate/re-evaluate action,
   breakdown, evidence/gaps, stale/loading/error states and privacy disclaimer.
   Add Vitest, React Testing Library, jest-dom and jsdom as development-only
   dependencies for automated component behavior tests.
5. **4.6 — Integration hardening and documentation (2–3 points):** migration
   upgrade/downgrade, PostgreSQL/pgvector integration tests, regression gates,
   `docs/week-4.md`, architecture/README updates and final privacy review.

Every story carries its own tests and file list. The order is mandatory:
foundation → working CLI → REST/observability → UI → integration hardening. UI work
must not begin before the CLI story passes its quality gate.

## 9. W4-ADR-08 — Security, privacy and observability

### Decision

- Keep API/database binds on `127.0.0.1`; this ADR does not make the product safe for
  public or multi-user deployment.
- Treat job/profile content as data only. Do not interpolate it into SQL, shell
  commands, prompts, logs or exception text.
- Bound input/excerpt/result sizes and reuse existing Pydantic/SQLAlchemy parameter
  handling.
- Logs contain evaluation id, profile/job ids, duration, versions, freshness and
  outcome code; never full text, email or evidence excerpts.
- A remote provider configuration does not exist in v1. Adding one requires explicit
  user approval, threat/privacy review and a separate story.
- Matching is advisory. UI/CLI/API wording must state that the score is indicative
  and does not perform or guarantee a job application.

## 10. Test architecture and quality gates

Minimum automated coverage:

- **Domain:** 0/100 boundaries, rounding, renormalized weights, no applicable
  dimensions, explicit missing evidence, mandatory markers/negation, Unicode and
  language fixtures, repeatability, hash-vector determinism and fallback.
- **Persistence:** idempotency identity, append-only version/input changes,
  current/stale detection, constraints, vector dimension compatibility and
  upgrade/downgrade against PostgreSQL with pgvector.
- **CLI:** all commands, JSON purity, exit codes and safe errors without network.
- **API:** 200/201 idempotency, 404/422/503 mapping, pagination and response contract.
- **UI:** score/breakdown/gaps, not-applicable dimensions, stale/re-evaluate,
  loading/error/profile-missing states, keyboard access and advisory/privacy text.
- **Regression:** existing profile, PDF, job import and job search behavior remains
  unchanged; matching tests never call Remotive, Arbeitnow or an AI provider.

Repository gates remain the commands already used by CI:

```text
apps/api: ruff check app tests; pytest -q
apps/web: npm run lint; npm test; npm run build
```

The UI story adds the missing `npm test` script. Root-level npm scripts are not
invented by this ADR; the story records the project-specific equivalents.

## 11. Alternatives rejected

| Alternative | Reason rejected for v1 |
|---|---|
| LLM-generated score or requirement extraction | Non-deterministic, harder to explain, may require external transfer and introduces cost. |
| Sentence-transformer/ONNX model as default | Model downloads and runtime/image cost are unnecessary for the requested baseline. |
| Vector similarity directly in the score | Feature-hash similarity cannot prove a qualification and would weaken explainability. |
| Missing mandatory item as eligibility gate or total-score cap | Employer policy is not known; this would invent a decision rule. |
| Fixed zero for unstated dimensions | Conflates “not requested” with incompatibility. |
| Mutable upsert of the latest result | Loses auditability and makes formula/input changes harder to explain. |
| Store full input snapshots in every evaluation | Duplicates personal data and increases privacy exposure. |
| Background queue/microservice | Adds infrastructure with no current scale or latency requirement. |

## 12. Consequences and follow-up ownership

### Positive

- The public score is reproducible from persisted versions and structured evidence.
- No model download, inference server, paid API or personal-data transfer is needed.
- pgvector is used behind a replaceable provider without controlling the score.
- Stale results and re-evaluation are explicit and auditable.

### Trade-offs

- Literal extraction has lower recall and does not infer equivalent skills.
- Equal weights are a neutral MVP default, not a validated hiring model.
- Feature-hash similarity is lexical and collision-prone; it must remain labelled and
  diagnostic.
- Append-only rows require retention/deletion rules before public multi-user use.

### Required follow-up

1. @data-engineer validates and implements the physical schema/migration invariants.
2. @sm creates the focused stories in W4-ADR-07 and updates acceptance criteria.
3. @po revalidates each story; only Ready stories proceed to @dev.
4. @qa validates traceability, privacy, determinism and regressions before @devops
   prepares the remote PR.
