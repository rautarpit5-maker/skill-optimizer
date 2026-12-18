"use client";
import { useState } from "react";
import { post, type Criterion, type Scenario, type SessionInfo, type Settings } from "@/lib/api";

type Props = {
  session: SessionInfo; settings: Settings;
  scenarios: Scenario[]; evals: Criterion[];
  setScenarios: (s: Scenario[]) => void; setEvals: (e: Criterion[]) => void;
  onStart: () => void; onBack: () => void;
};

export default function ConfigStep({ session, settings, scenarios, evals, setScenarios, setEvals, onStart, onBack }: Props) {
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");

  const run = async (label: string, fn: () => Promise<void>) => {
    setError(""); setBusy(label);
    try { await fn(); } catch (e) { setError((e as Error).message); } finally { setBusy(""); }
  };

  const regenerate = () => run("Regenerating", async () => {
    const r = await post<{ scenarios: Scenario[]; evals: Criterion[] }>("/api/regenerate", {
      session_id: session.session_id, api_key: settings.apiKey, model: settings.model || null,
    });
    setScenarios(r.scenarios); setEvals(r.evals);
  });

  const start = () => run("Saving", async () => {
    await post("/api/update-config", { session_id: session.session_id, scenarios, evals });
    onStart();
  });

  const nextId = (p: string, xs: { id: string }[]) => `${p}${xs.length + 1}-${Math.random().toString(36).slice(2, 5)}`;

  return (
    <div className="space-y-8">
      <div>
        <h2 className="text-lg font-semibold">{session.name}</h2>
        <p className="text-sm text-muted">{session.files.length} files loaded. Edit the tests below, or regenerate them.</p>
      </div>

      <fieldset className="space-y-3">
        <legend className="font-medium">Test scenarios</legend>
        {scenarios.map((s, i) => (
          <div key={s.id} className="space-y-2 rounded-lg border border-line p-3">
            <div className="flex gap-2">
              <input aria-label="Scenario name" className="field" value={s.name}
                onChange={(e) => setScenarios(scenarios.map((x, j) => (j === i ? { ...x, name: e.target.value } : x)))} />
              <button className="btn-quiet" onClick={() => setScenarios(scenarios.filter((_, j) => j !== i))}>Remove</button>
            </div>
            <textarea aria-label="Scenario prompt" rows={3} className="field" value={s.prompt}
              onChange={(e) => setScenarios(scenarios.map((x, j) => (j === i ? { ...x, prompt: e.target.value } : x)))} />
          </div>
        ))}
        <button className="btn-quiet" onClick={() => setScenarios([...scenarios, { id: nextId("s", scenarios), name: "New scenario", prompt: "" }])}>
          Add scenario
        </button>
      </fieldset>

      <fieldset className="space-y-3">
        <legend className="font-medium">Evaluation criteria (yes/no)</legend>
        {evals.map((c, i) => (
          <div key={c.id} className="flex gap-2">
            <input aria-label="Criterion question" className="field" value={c.question}
              onChange={(e) => setEvals(evals.map((x, j) => (j === i ? { ...x, question: e.target.value } : x)))} />
            <button className="btn-quiet" onClick={() => setEvals(evals.filter((_, j) => j !== i))}>Remove</button>
          </div>
        ))}
        <button className="btn-quiet" onClick={() => setEvals([...evals, { id: nextId("e", evals), question: "" }])}>
          Add criterion
        </button>
      </fieldset>

      {error && <p role="alert" className="text-sm text-fail">{error}</p>}
      <div className="flex flex-wrap gap-2">
        <button className="btn-quiet" onClick={onBack}>Start over</button>
        <button className="btn-quiet" disabled={!!busy} onClick={regenerate}>{busy === "Regenerating" ? "Regenerating…" : "Regenerate"}</button>
        <button className="btn" disabled={!!busy || !scenarios.length || !evals.length || evals.some((e) => !e.question.trim()) || scenarios.some((s) => !s.prompt.trim())} onClick={start}>
          Start optimization
        </button>
      </div>
    </div>
  );
}
