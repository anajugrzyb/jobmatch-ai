import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import JobsPage from "@/app/jobs/page";

const job = { id: 2, title: "Backend Developer", company: "Acme", source: "remotive", source_url: null,
  description: "Python", location: "Remote", remote: true, tags: "Python", published_at: null };
const dimension = { state: "scored", score: 100, score_raw: "100.0000", matched: [], missing: [] };
const evaluation = { id: 9, profile_id: 1, job_id: 2, score: 100, score_raw: "100.0000", coverage: "1.0000",
  dimensions: { technical_skills: dimension, experience: dimension, education: dimension, mandatory_requirements: dimension },
  mandatory_gaps: [], reasons: [], engine_version: "rules-v1.0.0", config_version: "rules-v1.0.0",
  similarity: { provider: "local", value: null, warning: null }, freshness: "current", reused: false, created_at: null };

afterEach(() => vi.restoreAllMocks());

describe("JobsPage matching flow", () => {
  it("never evaluates on load and evaluates only after an explicit action", async () => {
    const fetchMock = vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = String(input);
      if (url.includes("/api/v1/profile")) return new Response(JSON.stringify({ id: 1 }), { status: 200 });
      if (url.includes("/matches/evaluations?") && !init?.method) return new Response("[]", { status: 200 });
      if (url.endsWith("/matches/evaluations") && init?.method === "POST") return new Response(JSON.stringify(evaluation), { status: 201 });
      if (url.includes("/api/v1/jobs")) return new Response(JSON.stringify([job]), { status: 200 });
      throw new Error(`Unexpected request: ${url}`);
    });
    render(<JobsPage />);
    const action = await screen.findByRole("button", { name: "Avaliar compatibilidade" });
    expect(fetchMock.mock.calls.filter(([, init]) => init?.method === "POST")).toHaveLength(0);
    fireEvent.click(action);
    await screen.findByText("Compatibilidade: 100/100");
    const posts = fetchMock.mock.calls.filter(([, init]) => init?.method === "POST");
    expect(posts).toHaveLength(1);
    expect(String(posts[0][0])).toContain("/api/v1/matches/evaluations");
    expect(JSON.parse(String(posts[0][1]?.body))).toEqual({ profile_id: 1, job_id: 2 });
  });

  it("distinguishes a missing profile from an unavailable local API", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url.includes("/api/v1/profile")) return new Response("null", { status: 200 });
      return new Response(JSON.stringify([job]), { status: 200 });
    });
    render(<JobsPage />);
    expect(await screen.findByText(/Crie ou carregue seu perfil para habilitar/)).toBeInTheDocument();
    await waitFor(() => expect(screen.getByRole("button", { name: "Avaliar compatibilidade" })).toBeDisabled());
  });

  it("keeps an explicit evaluation when the initial history arrives late", async () => {
    let resolveHistory!: (response: Response) => void;
    const history = new Promise<Response>((resolve) => { resolveHistory = resolve; });
    const fetchMock = vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = String(input);
      if (url.endsWith("/api/v1/profile")) return Response.json({ id: 1 });
      if (url.includes("/matches/evaluations?")) return history;
      if (url.endsWith("/matches/evaluations") && init?.method === "POST") {
        return Response.json(evaluation, { status: 201 });
      }
      if (url.includes("/api/v1/jobs")) return Response.json([job]);
      throw new Error(`Unexpected request: ${url}`);
    });

    render(<JobsPage />);
    const action = await screen.findByRole("button", { name: "Avaliar compatibilidade" });
    await waitFor(() => {
      expect(action).toBeEnabled();
      expect(fetchMock.mock.calls.some(([url]) => String(url).includes("/matches/evaluations?"))).toBe(true);
    });
    fireEvent.click(action);
    await screen.findByText("Compatibilidade: 100/100");

    await act(async () => { resolveHistory(Response.json([])); });
    expect(screen.getByText("Compatibilidade: 100/100")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Avaliar compatibilidade" })).not.toBeInTheDocument();
  });

  it("re-evaluates a stale result only when requested", async () => {
    const fetchMock = vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = String(input);
      if (url.endsWith("/api/v1/profile")) return Response.json({ id: 1 });
      if (url.includes("/matches/evaluations?")) {
        return Response.json([{ ...evaluation, freshness: "stale", score: 80 }]);
      }
      if (url.endsWith("/matches/evaluations/9/re-evaluate") && init?.method === "POST") {
        return Response.json({ ...evaluation, id: 10 }, { status: 201 });
      }
      if (url.includes("/api/v1/jobs")) return Response.json([job]);
      throw new Error(`Unexpected request: ${url}`);
    });

    render(<JobsPage />);
    await screen.findByText("Compatibilidade: 80/100");
    expect(fetchMock.mock.calls.filter(([, init]) => init?.method === "POST")).toHaveLength(0);
    fireEvent.click(screen.getByRole("button", { name: /reavaliar/i }));
    await screen.findByText("Compatibilidade: 100/100");
    const postUrls = fetchMock.mock.calls.filter(([, init]) => init?.method === "POST").map(([url]) => String(url));
    expect(postUrls).toEqual([expect.stringContaining("/matches/evaluations/9/re-evaluate")]);
  });
});
