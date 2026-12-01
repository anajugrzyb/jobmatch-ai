export type DimensionName =
  | "technical_skills"
  | "experience"
  | "education"
  | "mandatory_requirements";
export type DimensionState = "scored" | "not_applicable" | "insufficient_evidence";
export type EvidenceStatus = "proven" | "not_proven" | "insufficient_evidence";

export type Evidence = {
  criterion: string;
  source_field: string;
  source_excerpt: string;
  profile_field: string;
  profile_excerpt: string;
  status: EvidenceStatus;
};
export type Dimension = {
  state: DimensionState;
  score: number | null;
  score_raw: string | null;
  matched: Evidence[];
  missing: Evidence[];
};
export type Evaluation = {
  id: number;
  profile_id: number;
  job_id: number;
  score: number;
  score_raw: string | null;
  coverage: string | null;
  dimensions: Record<DimensionName, Dimension>;
  mandatory_gaps: Evidence[];
  reasons: Evidence[];
  engine_version: string;
  config_version: string;
  similarity: { provider: string; value: number | null; warning: Record<string, string> | null };
  freshness: "current" | "stale";
  reused: boolean;
  created_at: string | null;
};
