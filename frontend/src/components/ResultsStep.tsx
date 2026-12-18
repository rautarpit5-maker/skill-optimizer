"use client";
import { API, pct, type Result, type SessionInfo } from "@/lib/api";

type Props = { session: SessionInfo; result: Result; onRestart: () => void };

export default function ResultsStep({ session, result, onRestart }: Props) {
  const gain = result.final_score - result.baseline_score;
  return (
    <div className="space-y-6">
      <div>
        <h2 className="text-2xl font-semibold">
          {pct(result.baseline_score)} to {pct(result.final_score)}
        </h2>
        <p className="text-sm text-muted">
          {result.stopped ? "Stopped early. " : ""}
          {gain > 0 ? `Pass rate improved by ${Math.round(gain * 100)} points.` : "No change improved the pass rate."}
        </p>
      </div>

      <div className="flex gap-2">
        <a className="btn" href={`${API}/api/download/${session.session_id}`}>Download improved skill</a>
        <button className="btn-quiet" onClick={onRestart}>Optimize another</button>
      </div>

      <div>
        <h3 className="mb-2 font-medium">Changelog</h3>
        {result.changelog.length === 0 ? (
          <p className="text-sm text-muted">No rounds ran.</p>
        ) : (
          <ul className="space-y-2 text-sm">
            {result.changelog.map((c) => (
              <li key={c.round} className="rounded-md border border-line p-3">
                <span className={c.kept ? "font-medium text-pass" : "font-medium text-fail"}>
                  Round {c.round}: {c.kept ? "kept" : "reverted"} ({pct(c.score)})
                </span>
                <p>{c.change}</p>
                <p className="text-muted">{c.strategy}. {c.root_cause}</p>
              </li>
            ))}
          </ul>
        )}
      </div>

      <details>
        <summary className="cursor-pointer font-medium">Final SKILL.md</summary>
        <pre className="mt-2 max-h-96 overflow-auto whitespace-pre-wrap rounded-md bg-bench p-3 text-xs">{result.final_skill_md}</pre>
      </details>
    </div>
  );
}
