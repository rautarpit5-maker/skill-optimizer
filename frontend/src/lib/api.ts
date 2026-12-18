export const API = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8891";

export type Scenario = { id: string; name: string; prompt: string };
export type Criterion = { id: string; question: string };
export type SessionInfo = { session_id: string; name: string; files: string[] };
export type Change = { round: number; strategy: string; change: string; root_cause: string; score: number; kept: boolean };
export type Point = { round: number; score: number; best: number; kept: boolean };
export type Result = {
  stopped: boolean; baseline_score: number; final_score: number;
  final_skill_md: string; changelog: Change[]; history: Point[];
};
export type Settings = { apiKey: string; model: string };

async function parse<T>(r: Response): Promise<T> {
  if (!r.ok) {
    const body = await r.json().catch(() => ({}));
    throw new Error(body.detail ?? `Request failed (${r.status})`);
  }
  return r.json();
}

export const post = <T,>(path: string, body?: unknown) =>
  fetch(`${API}${path}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: body ? JSON.stringify(body) : undefined,
  }).then((r) => parse<T>(r));

export const get = <T,>(path: string) => fetch(`${API}${path}`).then((r) => parse<T>(r));

export const upload = (file: File) => {
  const form = new FormData();
  form.append("file", file);
  return fetch(`${API}/api/upload`, { method: "POST", body: form }).then((r) => parse<SessionInfo>(r));
};

export const pct = (n: number) => `${Math.round(n * 100)}%`;
