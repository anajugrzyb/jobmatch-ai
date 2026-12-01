import { afterEach, describe, expect, it, vi } from "vitest";
import { evaluate, parseEvaluation } from "@/matching/api";

const dimension = { state: "scored", score: 100, score_raw: "100.0000", matched: [], missing: [] };
const validEvaluation = {
  id: 1, profile_id: 1, job_id: 2, score: 100, score_raw: "100.0000", coverage: "1.0000",
  dimensions: {
    technical_skills: dimension, experience: dimension, education: dimension,
    mandatory_requirements: dimension,
  },
  mandatory_gaps: [], reasons: [], engine_version: "rules-v1.0.0", config_version: "rules-v1.0.0",
  similarity: { provider: "local-feature-hash", value: 0.5, warning: null },
  freshness: "current", reused: false, created_at: null,
};

afterEach(() => vi.restoreAllMocks());

describe("parseEvaluation", () => {
  it("rejects permissive or incomplete nested API payloads", () => {
    expect(() => parseEvaluation({ id: 1, score: 90, dimensions: {} })).toThrow("Resposta de matching inesperada");
  });

  it.each([
    { ...validEvaluation, id: 0 },
    { ...validEvaluation, score: Number.NaN },
    { ...validEvaluation, score: 75.5 },
    { ...validEvaluation, similarity: { ...validEvaluation.similarity, value: Number.POSITIVE_INFINITY } },
    { ...validEvaluation, similarity: { ...validEvaluation.similarity, value: 1.1 } },
  ])("rejects invalid scalar values", (payload) => {
    expect(() => parseEvaluation(payload)).toThrow("Resposta de matching inesperada");
  });

  it.each([
    [404, "Perfil, vaga ou avaliação não encontrada."],
    [422, "Não há critérios suficientes para avaliar esta vaga."],
    [503, "O matching local está temporariamente indisponível."],
    [500, "Não foi possível concluir o matching."],
  ])("maps HTTP %s to a safe actionable message", async (status, expected) => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response(JSON.stringify({
      detail: { code: "internal", message: "internal text must not be shown" },
    }), { status }));
    await expect(evaluate("http://local", 1, 2)).rejects.toThrow(expected);
  });

  it("does not surface details from network errors or invalid JSON", async () => {
    const fetchMock = vi.spyOn(globalThis, "fetch");
    fetchMock.mockRejectedValueOnce(new Error("internal network detail"));
    fetchMock.mockResolvedValueOnce(new Response("internal response detail"));
    await expect(evaluate("http://local", 1, 2)).rejects.toThrow("Não foi possível concluir o matching.");
    await expect(evaluate("http://local", 1, 2)).rejects.toThrow("Resposta de matching inesperada.");
  });
});
