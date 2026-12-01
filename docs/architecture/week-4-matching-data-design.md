# Week 4 matching data design

**Status:** Approved for Story 4.2 implementation  
**Owner:** @data-engineer  
**Date:** 2026-11-11  
**Sources:** W4-ADR-04, W4-ADR-05, Story 4.2

## Access patterns and invariants

The foundation must support these operations without changing historical rows:

1. create an evaluation for a profile/job/input/version identity;
2. return the existing row when that identity is retried;
3. list evaluations by profile and optionally by job, newest first;
4. compare stored fingerprints with current fingerprints to report `current` or `stale`;
5. persist an optional 256-dimension lexical diagnostic without making it evidence or score.

The idempotency identity is the tuple `(profile_id, job_id, profile_fingerprint,
job_fingerprint, engine_version, config_version, provider_id, provider_version)`.
Fingerprints are lower-case SHA-256 hex values. Score and coverage fields are nullable
until Story 4.3 calculates them, but database checks constrain any non-null value.

## Physical model

Story 4.2 adds one append-only table, `match_evaluations`.

| Column | Type | Null | Purpose |
|---|---|---:|---|
| `id` | bigint identity PK | no | Local evaluation identifier. |
| `profile_id` | integer FK | no | References `professional_profiles.id`. |
| `job_id` | integer FK | no | References `jobs.id`. |
| `profile_fingerprint` | char(64) | no | Canonical matching-relevant profile hash. |
| `job_fingerprint` | char(64) | no | Canonical matching-relevant job hash. |
| `engine_version` | varchar(64) | no | Scoring engine identity. |
| `config_version` | varchar(64) | no | Rule/config identity. |
| `provider_id` | varchar(64) | no | Similarity provider identity. |
| `provider_version` | varchar(64) | no | Provider implementation version. |
| `vector_dimension` | smallint | no | Must be 256 for `local-feature-hash-v1`. |
| `score` | smallint | yes | Public score, constrained to 0..100. |
| `score_raw` | numeric(7,4) | yes | Reproducible raw score, constrained to 0..100. |
| `coverage` | numeric(5,4) | yes | Scored-dimension coverage, constrained to 0..1. |
| `dimensions` | jsonb | no | Versioned component payload; object only. |
| `mandatory_gaps` | jsonb | no | Structured gaps; array only. |
| `reasons` | jsonb | no | Bounded structured explanations; array only. |
| `lexical_vector` | vector(256) | yes | Optional local diagnostic vector. |
| `lexical_similarity` | numeric(6,5) | yes | Optional cosine similarity, constrained to 0..1. |
| `vector_warning` | jsonb | yes | Stable warning object when the diagnostic degrades. |
| `created_at` | timestamptz | no | Immutable creation time. |

JSONB is selected for versioned explanation payloads because Story 4.3 has not yet
stabilized their internal cardinality. Normalized profile/job identity, versions,
scores, timestamps and vector metadata remain relational and constrained. Full input
snapshots are deliberately not stored. A later normalization migration requires an
observed query need and is not part of Story 4.2.

There is no `updated_at`: the table is append-only. The repository does not expose an
update method. A changed input or version creates another row.

## Constraints and indexes

- Foreign keys use `ON DELETE CASCADE`. Deleting the source profile or job is an
  explicit privacy deletion and must not leave derived evidence orphaned.
- A unique constraint on the complete idempotency identity makes retries safe under
  concurrency.
- SHA-256 format checks reject malformed fingerprints.
- Checks constrain scores, coverage, similarity, JSON container kinds and positive
  vector dimensions.
- Provider compatibility requires `local-feature-hash-v1` to use dimension 256.
- `(profile_id, created_at DESC)` and `(job_id, created_at DESC)` indexes serve the
  expected list and latest-result reads. No approximate vector index is created
  without a benchmark.

## Vector failure boundary

The vector is optional and never participates in score or proof. Encoding validates
dimension and finite values before persistence. Repository creation first writes the
relational evaluation. Vector attachment is attempted inside a savepoint; a vector
data/statement error rolls back only the diagnostic attachment and stores a bounded
warning object. Unrelated database errors are not masked. Vector reads validate
provider/version/dimension before comparison and return a warning instead of
comparing incompatible values.

## Fingerprint canonicalization

Fingerprint inputs are field-labelled and length-delimited before SHA-256 hashing.
This prevents ambiguous concatenation. `None` is normalized to an empty string; text
is Unicode NFKC-normalized and line endings/whitespace are collapsed.

- profile fields: `skills`, `experience`, `education`;
- job fields: `title`, `tags`, `description`.

Name, email, location, company, source URL and other unrelated values are excluded.

## Migration and rollback

Revision `0004` depends on `0003`. Upgrade creates only `match_evaluations`, its
constraints and indexes. Downgrade drops only the new table. It does not drop the
existing `vector` extension because revision `0001` owns it. Migration validation is
performed against a disposable local PostgreSQL/pgvector database; no user database
is required or modified.

## Security and retention

The table stores derived hashes and bounded structured outputs, not full profile or
job documents. Application logs must use identifiers and stable outcome codes only.
No remote provider exists in this design. Until authentication and multi-user
isolation exist, the database and API remain local-only as documented for the MVP.
