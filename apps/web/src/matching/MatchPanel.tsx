import type { DimensionName, Evaluation, Evidence } from "@/matching/types";

const labels: Record<DimensionName, string> = {
  technical_skills: "Habilidades técnicas",
  experience: "Experiência",
  education: "Formação",
  mandatory_requirements: "Requisitos obrigatórios",
};
const stateLabels = {
  not_applicable: "Não solicitado na vaga",
  insufficient_evidence: "Evidência insuficiente",
};

function EvidenceList({ title, items }: { title: string; items: Evidence[] }) {
  if (items.length === 0) return null;
  return <div className="mt-3"><h5 className="text-sm font-semibold text-slate-200">{title}</h5>
    <ul className="mt-2 space-y-2 text-sm text-slate-300">{items.map((item, index) =>
      <li key={`${item.criterion}-${index}`} className="rounded-lg bg-slate-950/70 p-3">
        <span className="font-medium text-white">{item.criterion}</span> — {item.status}
        {item.source_excerpt && <p className="mt-1 text-slate-400">Vaga: “{item.source_excerpt}”</p>}
        {item.profile_excerpt && <p className="mt-1 text-slate-400">Perfil: “{item.profile_excerpt}”</p>}
      </li>)}</ul>
  </div>;
}

export function MatchPanel({ evaluation, onReEvaluate, busy }: {
  evaluation: Evaluation; onReEvaluate: () => void; busy: boolean;
}) {
  const coverage = evaluation.coverage ?? "não informada";
  return <section aria-label="Resultado de compatibilidade" className="mt-5 rounded-xl border border-cyan-800 bg-cyan-950/20 p-4">
    <div className="flex flex-wrap items-start justify-between gap-3">
      <div><h4 className="text-lg font-semibold">Compatibilidade: {evaluation.score}/100</h4>
        <p className="text-sm text-slate-300">Abrangência: {coverage} · Resultado {evaluation.freshness === "current" ? "atual" : "desatualizado"}</p>
        <p className="text-xs text-slate-400">Motor {evaluation.engine_version} · Configuração {evaluation.config_version}</p></div>
      {evaluation.freshness === "stale" && <button type="button" onClick={onReEvaluate} disabled={busy} aria-busy={busy}
        className="rounded-lg border border-amber-400 px-4 py-2 text-sm font-semibold text-amber-200 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-cyan-300 disabled:opacity-50">
        {busy ? "Reavaliando..." : "Reavaliar"}</button>}
    </div>
    {evaluation.freshness === "stale" && <p role="status" className="mt-3 rounded-lg border border-amber-700 bg-amber-950/30 p-3 text-sm text-amber-200">O perfil ou a vaga mudou desde esta avaliação.</p>}
    <div className="mt-4 grid gap-3 md:grid-cols-2">{(Object.keys(labels) as DimensionName[]).map((name) => {
      const dimension = evaluation.dimensions[name];
      return <article key={name} className="rounded-lg border border-slate-700 bg-slate-900 p-4">
        <h4 className="font-semibold">{labels[name]}</h4>
        <p className="mt-1 text-sm text-cyan-300">{dimension.state === "scored" ? `${dimension.score}/100` : stateLabels[dimension.state]}</p>
        <EvidenceList title="Evidências encontradas" items={dimension.matched} />
        <EvidenceList title="Lacunas" items={dimension.missing} />
      </article>;
    })}</div>
    <EvidenceList title="Lacunas obrigatórias" items={evaluation.mandatory_gaps} />
    <EvidenceList title="Justificativas" items={evaluation.reasons} />
    <p className="mt-4 rounded-lg border border-slate-700 p-3 text-sm text-slate-300">Score indicativo: não garante adequação e não realiza candidatura. Revise as evidências antes de decidir.</p>
  </section>;
}
