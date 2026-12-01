import type { Dimension, DimensionName, Evaluation, Evidence } from "@/matching/types";

const dimensionNames: DimensionName[] = [
  "technical_skills", "experience", "education", "mandatory_requirements",
];
const states = new Set(["scored", "not_applicable", "insufficient_evidence"]);
const evidenceStates = new Set(["proven", "not_proven", "insufficient_evidence"]);
const isObject = (value: unknown): value is Record<string, unknown> =>
  typeof value === "object" && value !== null && !Array.isArray(value);
const isNullableString = (value: unknown): value is string | null => value === null || typeof value === "string";

function parseEvidence(value: unknown): Evidence {
  if (!isObject(value) || typeof value.criterion !== "string" ||
      typeof value.source_field !== "string" || typeof value.source_excerpt !== "string" ||
      typeof value.profile_field !== "string" || typeof value.profile_excerpt !== "string" ||
      typeof value.status !== "string" || !evidenceStates.has(value.status)) {
    throw new Error("Resposta de matching inesperada.");
  }
  return value as Evidence;
}

function parseDimension(value: unknown): Dimension {
  if (!isObject(value) || typeof value.state !== "string" || !states.has(value.state) ||
      !(value.score === null || (typeof value.score === "number" && value.score >= 0 && value.score <= 100)) ||
      !isNullableString(value.score_raw) || !Array.isArray(value.matched) || !Array.isArray(value.missing)) {
    throw new Error("Resposta de matching inesperada.");
  }
  return {
    state: value.state as Dimension["state"], score: value.score, score_raw: value.score_raw,
    matched: value.matched.map(parseEvidence), missing: value.missing.map(parseEvidence),
  };
}

export function parseEvaluation(value: unknown): Evaluation {
  if (!isObject(value) || !Number.isInteger(value.id) || (value.id as number) <= 0 ||
      !Number.isInteger(value.profile_id) || (value.profile_id as number) <= 0 ||
      !Number.isInteger(value.job_id) || (value.job_id as number) <= 0 ||
      typeof value.score !== "number" || !Number.isFinite(value.score) ||
      !Number.isInteger(value.score) || value.score < 0 || value.score > 100 ||
      !isNullableString(value.score_raw) || !isNullableString(value.coverage) || !isObject(value.dimensions) ||
      !Array.isArray(value.mandatory_gaps) || !Array.isArray(value.reasons) ||
      typeof value.engine_version !== "string" || typeof value.config_version !== "string" ||
      !isObject(value.similarity) || typeof value.similarity.provider !== "string" ||
      !(value.similarity.value === null ||
        (typeof value.similarity.value === "number" && Number.isFinite(value.similarity.value) &&
          value.similarity.value >= 0 && value.similarity.value <= 1)) ||
      !(value.similarity.warning === null || (isObject(value.similarity.warning) && Object.values(value.similarity.warning).every((item) => typeof item === "string"))) ||
      (value.freshness !== "current" && value.freshness !== "stale") || typeof value.reused !== "boolean" ||
      !isNullableString(value.created_at)) throw new Error("Resposta de matching inesperada.");
  const dimensions = {} as Record<DimensionName, Dimension>;
  for (const name of dimensionNames) dimensions[name] = parseDimension(value.dimensions[name]);
  return {
    id: value.id as number, profile_id: value.profile_id as number, job_id: value.job_id as number,
    score: value.score, score_raw: value.score_raw, coverage: value.coverage, dimensions,
    mandatory_gaps: value.mandatory_gaps.map(parseEvidence), reasons: value.reasons.map(parseEvidence),
    engine_version: value.engine_version, config_version: value.config_version,
    similarity: value.similarity as Evaluation["similarity"],
    freshness: value.freshness, reused: value.reused, created_at: value.created_at,
  };
}

async function requestJson(url: string, init?: RequestInit): Promise<unknown> {
  const response = await fetch(url, init).catch(() => {
    throw new Error("Não foi possível concluir o matching.");
  });
  if (response.status === 404) throw new Error("Perfil, vaga ou avaliação não encontrada.");
  if (response.status === 422) throw new Error("Não há critérios suficientes para avaliar esta vaga.");
  if (response.status === 503) throw new Error("O matching local está temporariamente indisponível.");
  if (!response.ok) throw new Error("Não foi possível concluir o matching.");
  return response.json().catch(() => {
    throw new Error("Resposta de matching inesperada.");
  });
}

async function request(url: string, init?: RequestInit): Promise<Evaluation> {
  return parseEvaluation(await requestJson(url, init));
}

export async function listEvaluations(api: string, profileId: number): Promise<Evaluation[]> {
  const value = await requestJson(`${api}/api/v1/matches/evaluations?profile_id=${profileId}&limit=100&offset=0`);
  if (!Array.isArray(value)) throw new Error("Resposta de matching inesperada.");
  return value.map(parseEvaluation);
}
export const evaluate = (api: string, profileId: number, jobId: number) => request(
  `${api}/api/v1/matches/evaluations`,
  { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ profile_id: profileId, job_id: jobId }) },
);
export const reEvaluate = (api: string, id: number) => request(
  `${api}/api/v1/matches/evaluations/${id}/re-evaluate`, { method: "POST" },
);
