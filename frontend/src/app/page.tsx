"use client";
import { useState } from "react";
import UploadStep from "@/components/UploadStep";
import ConfigStep from "@/components/ConfigStep";
import RunningStep from "@/components/RunningStep";
import ResultsStep from "@/components/ResultsStep";
import type { Criterion, Result, Scenario, SessionInfo, Settings } from "@/lib/api";

const STEPS = ["Upload", "Configure", "Optimize", "Results"];

export default function Home() {
  const [step, setStep] = useState(0);
  const [session, setSession] = useState<SessionInfo | null>(null);
  const [settings, setSettings] = useState<Settings>({ apiKey: "", model: "" });
  const [scenarios, setScenarios] = useState<Scenario[]>([]);
  const [evals, setEvals] = useState<Criterion[]>([]);
  const [result, setResult] = useState<Result | null>(null);

  const reset = () => { setStep(0); setSession(null); setResult(null); };

  return (
    <main className="mx-auto max-w-3xl px-5 py-10">
      <h1 className="text-3xl font-semibold tracking-tight">Skill optimizer</h1>
      <p className="mt-1 max-w-prose text-muted">
        Upload an agent skill. Three agents test it, find what fails, and rewrite it one change at a time.
      </p>
      <ol className="mt-6 flex gap-2 text-sm" aria-label="Progress">
        {STEPS.map((s, i) => (
          <li key={s} aria-current={i === step ? "step" : undefined}
              className={`rounded-full border px-3 py-1 ${i === step ? "border-signal bg-signal text-white" : i < step ? "border-pass text-pass" : "border-line text-muted"}`}>
            {s}
          </li>
        ))}
      </ol>
      <section className="mt-6 rounded-xl border border-line bg-sheet p-6">
        {step === 0 && (
          <UploadStep settings={settings} onSettings={setSettings}
            onReady={(s, sc, ev) => { setSession(s); setScenarios(sc); setEvals(ev); setStep(1); }} />
        )}
        {step === 1 && session && (
          <ConfigStep session={session} settings={settings} scenarios={scenarios} evals={evals}
            setScenarios={setScenarios} setEvals={setEvals} onStart={() => setStep(2)} onBack={reset} />
        )}
        {step === 2 && session && (
          <RunningStep session={session} settings={settings} onDone={(r) => { setResult(r); setStep(3); }} />
        )}
        {step === 3 && session && result && <ResultsStep session={session} result={result} onRestart={reset} />}
      </section>
    </main>
  );
}
