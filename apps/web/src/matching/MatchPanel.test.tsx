import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { MatchPanel } from "@/matching/MatchPanel";
import type { Dimension, Evaluation } from "@/matching/types";

const evidence = {
  criterion: "Python", source_field: "tags", source_excerpt: "Python obrigatório",
  profile_field: "skills", profile_excerpt: "Python", status: "proven" as const,
};
const scored: Dimension = { state: "scored", score: 80, score_raw: "80.0000", matched: [evidence], missing: [] };
const evaluation: Evaluation = {
  id: 7, profile_id: 1, job_id: 2, score: 75, score_raw: "75.0000", coverage: "0.7500",
  dimensions: {
    technical_skills: scored,
    experience: { state: "insufficient_evidence", score: null, score_raw: null, matched: [], missing: [] },
    education: { state: "not_applicable", score: null, score_raw: null, matched: [], missing: [] },
    mandatory_requirements: scored,
  },
  mandatory_gaps: [{ ...evidence, criterion: "Docker", status: "not_proven" }], reasons: [evidence],
  engine_version: "rules-v1.0.0", config_version: "rules-v1.0.0", freshness: "stale", reused: true, created_at: null,
  similarity: { provider: "local-feature-hash", value: null, warning: null },
};

describe("MatchPanel", () => {
  it("renders the API values, non-scored states, gaps and advisory text", () => {
    render(<MatchPanel evaluation={evaluation} busy={false} onReEvaluate={() => undefined} />);
    expect(screen.getByText("Compatibilidade: 75/100")).toBeInTheDocument();
    expect(screen.getByText(/Abrangência: 0.7500/)).toBeInTheDocument();
    expect(screen.getByText("Não solicitado na vaga")).toBeInTheDocument();
    expect(screen.getByText("Evidência insuficiente")).toBeInTheDocument();
    expect(screen.getByText("Docker", { exact: false })).toBeInTheDocument();
    expect(screen.getByText(/não realiza candidatura/i)).toBeInTheDocument();
  });

  it("supports explicit keyboard-accessible re-evaluation", () => {
    const onReEvaluate = vi.fn();
    render(<MatchPanel evaluation={evaluation} busy={false} onReEvaluate={onReEvaluate} />);
    fireEvent.click(screen.getByRole("button", { name: "Reavaliar" }));
    expect(onReEvaluate).toHaveBeenCalledOnce();
  });
});
