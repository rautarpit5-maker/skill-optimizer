"use client";
import { useEffect, useRef, useState } from "react";
import { CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { API, pct, post, type Result, type SessionInfo, type Settings } from "@/lib/api";

type Ev = Record<string, any>;
type Props = { session: SessionInfo; settings: Settings; onDone: (r: Result) => void };

export default function RunningStep({ session, settings, onDone }: Props) {
  const [maxRounds, setMaxRounds] = useState(20);
  const [started, setStarted] = useState(false);
  const [log, setLog] = useState<string[]>([]);
  const [points, setPoints] = useState<{ round: number; score: number; best: number }[]>([]);
  const [error, setError] = useState("");
  const source = useRef<EventSource | null>(null);

  useEffect(() => () => source.current?.close(), []);

  async function start() {
    setError(""); setStarted(true);
    try {
      await post(`/api/start/${session.session_id}`, { max_rounds: maxRounds, model: settings.model || null, api_key: settings.apiKey });
    } catch (e) { setError((e as Error).message); setStarted(false); return; }

    const es = new EventSource(`${API}/api/stream/${session.session_id}`);
    source.current = es;
    es.onmessage = (m) => {
      const ev: Ev = JSON.parse(m.data);
      const add = (t: string) => setLog((l) => [...l, t]);
      switch (ev.type) {
        case "status": add(ev.message); break;
        case "baseline":
          add(`Baseline: ${ev.passed}/${ev.total} checks passed (${pct(ev.score)})`);
          setPoints([{ round: 0, score: ev.score * 100, best: ev.score * 100 }]); break;
        case "round_start": add(`Round ${ev.round}: diagnosing failures`); break;
        case "analysis": add(`Strategy ${ev.strategy}: ${ev.root_cause}`); break;
        case "mutation": add(ev.valid ? `Change: ${ev.summary}` : "Mutator proposed no usable change"); break;
        case "round_result":
          add(`Score ${pct(ev.score)} - ${ev.kept ? "kept" : "reverted"}`);
          setPoints((p) => [...p, { round: ev.round, score: ev.score * 100, best: ev.best_score * 100 }]); break;
        case "error": setError(ev.message); setStarted(false); es.close(); break;
        case "done": es.close(); onDone(ev as unknown as Result); break;
      }
    };
    es.onerror = () => { /* EventSource retries; the server replays from the start */ };
  }

  return (
    <div className="space-y-5">
      {!started ? (
        <div className="flex items-end gap-3">
          <label className="text-sm">
            Max rounds (1-50)
            <input type="number" min={1} max={50} className="field mt-1 w-28" value={maxRounds}
              onChange={(e) => setMaxRounds(Number(e.target.value))} />
          </label>
          <button className="btn" onClick={start}>Run</button>
        </div>
      ) : (
        <button className="btn-quiet" onClick={() => post(`/api/stop/${session.session_id}`)}>Stop after this round</button>
      )}

      {points.length > 0 && (
        <div className="h-56" role="img" aria-label="Pass rate by round">
          <ResponsiveContainer>
            <LineChart data={points}>
              <CartesianGrid stroke="#c9d5d7" strokeDasharray="3 3" />
              <XAxis dataKey="round" />
              <YAxis domain={[0, 100]} unit="%" />
              <Tooltip formatter={(v: number) => `${Math.round(v)}%`} />
              <Line dataKey="best" name="Best" stroke="#2f4bff" strokeWidth={2.5} dot={false} />
              <Line dataKey="score" name="This round" stroke="#5b727b" strokeDasharray="4 3" />
            </LineChart>
          </ResponsiveContainer>
        </div>
      )}

      <ul className="max-h-64 space-y-1 overflow-auto text-sm" aria-live="polite">
        {log.map((l, i) => <li key={i} className="border-l-2 border-line pl-3">{l}</li>)}
      </ul>
      {error && <p role="alert" className="text-sm text-fail">{error}</p>}
    </div>
  );
}
