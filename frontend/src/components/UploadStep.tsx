"use client";
import { useEffect, useState } from "react";
import { get, post, upload, type Criterion, type Scenario, type SessionInfo, type Settings } from "@/lib/api";

type Props = {
  settings: Settings;
  onSettings: (s: Settings) => void;
  onReady: (s: SessionInfo, sc: Scenario[], ev: Criterion[]) => void;
};

export default function UploadStep({ settings, onSettings, onReady }: Props) {
  const [examples, setExamples] = useState<string[]>([]);
  const [models, setModels] = useState<{ default: string; suggested: string[] }>({ default: "", suggested: [] });
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");

  useEffect(() => {
    get<{ examples: string[] }>("/api/examples").then((r) => setExamples(r.examples)).catch(() => {});
    get<typeof models>("/api/models").then(setModels).catch(() => {});
  }, []);

  async function go(load: () => Promise<SessionInfo>, label: string) {
    if (!settings.apiKey) return setError("Enter your Gemini API key first.");
    setError(""); setBusy(label);
    try {
      const s = await load();
      setBusy("Generating test scenarios and criteria");
      const a = await post<{ scenarios: Scenario[]; evals: Criterion[] }>("/api/analyze", {
        session_id: s.session_id, api_key: settings.apiKey, model: settings.model || null,
      });
      onReady(s, a.scenarios, a.evals);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy("");
    }
  }

  return (
    <div className="space-y-5">
      <div className="grid gap-4 sm:grid-cols-2">
        <label className="block text-sm">
          Gemini API key
          <input type="password" className="field mt-1" value={settings.apiKey} autoComplete="off"
            onChange={(e) => onSettings({ ...settings, apiKey: e.target.value })} />
          <span className="text-xs text-muted">Kept in memory only. Get one at aistudio.google.com/apikey.</span>
        </label>
        <label className="block text-sm">
          Model
          <input list="models" className="field mt-1" value={settings.model} placeholder={models.default}
            onChange={(e) => onSettings({ ...settings, model: e.target.value })} />
          <datalist id="models">{models.suggested.map((m) => <option key={m} value={m} />)}</datalist>
          <span className="text-xs text-muted">Leave empty to use the server default.</span>
        </label>
      </div>

      <label className="block cursor-pointer rounded-lg border-2 border-dashed border-line p-8 text-center hover:border-signal">
        <span className="font-medium">Choose a skill .zip</span>
        <span className="block text-sm text-muted">The zip must contain SKILL.md. Text files only, 10MB max.</span>
        <input type="file" accept=".zip" className="sr-only" disabled={!!busy}
          onChange={(e) => { const f = e.target.files?.[0]; if (f) go(() => upload(f), "Uploading skill"); }} />
      </label>

      {examples.length > 0 && (
        <div>
          <p className="mb-2 text-sm text-muted">Or try an example skill</p>
          <div className="flex flex-wrap gap-2">
            {examples.map((n) => (
              <button key={n} className="btn-quiet" disabled={!!busy}
                onClick={() => go(() => post<SessionInfo>(`/api/examples/${n}/load`), `Loading ${n}`)}>
                {n}
              </button>
            ))}
          </div>
        </div>
      )}

      {busy && <p role="status" className="text-sm text-signal">{busy}…</p>}
      {error && <p role="alert" className="text-sm text-fail">{error}</p>}
    </div>
  );
}
