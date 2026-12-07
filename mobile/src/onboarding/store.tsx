import { createContext, useCallback, useContext, useMemo, useState, type ReactNode } from "react";
import { Platform } from "react-native";
import type { Analysis, Answer, Answers, AutomateOption, Question, Questions } from "../api/types";

/** Onboarding happens before sign-in, so its answers live here until sign-in finishes it. */
type Draft = {
  answers: Answers;
  /** Step 3 picks, in the order they were picked. */
  picks: string[];
  /** Step 4 details for each pick. */
  details: Record<string, Answers>;
  /** Options shown in step 3, so step 4 knows each pick's details and category. */
  options: Record<string, AutomateOption>;
  analysis: Analysis | null;
  plan: "free" | "pro" | "max" | null;
  period: "week" | "month";
};

type Store = Draft & {
  questions: Questions | null;
  setQuestions: (q: Questions) => void;
  answer: (id: string, a: Answer) => void;
  togglePick: (o: AutomateOption) => void;
  setDetail: (pick: string, field: string, a: Answer) => void;
  setAnalysis: (a: Analysis | null) => void;
  choosePlan: (plan: "free" | "pro" | "max", period?: "week" | "month") => void;
  reset: () => void;
};

const fresh = (): Draft => ({
  // The phone type is detected, never asked.
  answers: { device: { value: Platform.OS } },
  picks: [],
  details: {},
  options: {},
  analysis: null,
  plan: null,
  period: "month",
});

const Ctx = createContext<Store | null>(null);

export function OnboardingProvider({ children }: { children: ReactNode }) {
  const [draft, setDraft] = useState<Draft>(fresh);
  const [questions, setQuestions] = useState<Questions | null>(null);

  const answer = useCallback((id: string, a: Answer) => {
    setDraft((d) => ({ ...d, answers: { ...d.answers, [id]: a }, analysis: null }));
  }, []);
  const togglePick = useCallback((o: AutomateOption) => {
    setDraft((d) => ({
      ...d,
      picks: d.picks.includes(o.id) ? d.picks.filter((p) => p !== o.id) : [...d.picks, o.id],
      options: { ...d.options, [o.id]: o },
      analysis: null,
    }));
  }, []);
  const setDetail = useCallback((pick: string, field: string, a: Answer) => {
    setDraft((d) => ({ ...d, details: { ...d.details, [pick]: { ...(d.details[pick] ?? {}), [field]: a } } }));
  }, []);
  const setAnalysis = useCallback((analysis: Analysis | null) => setDraft((d) => ({ ...d, analysis })), []);
  const choosePlan = useCallback(
    (plan: "free" | "pro" | "max", period?: "week" | "month") =>
      setDraft((d) => ({ ...d, plan, period: period ?? d.period })),
    [],
  );
  const reset = useCallback(() => setDraft(fresh()), []);

  const value = useMemo(
    () => ({ ...draft, questions, setQuestions, answer, togglePick, setDetail, setAnalysis, choosePlan, reset }),
    [draft, questions, answer, togglePick, setDetail, setAnalysis, choosePlan, reset],
  );
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export function useOnboarding(): Store {
  const s = useContext(Ctx);
  if (!s) throw new Error("useOnboarding must be used inside OnboardingProvider");
  return s;
}

/** Mirrors the server's `visible()`: follow-ups appear only for what was picked. */
export function jobGroups(q: Questions | null, answers: Answers): string[] {
  const jobs = q?.questions.find((x) => x.id === "jobs")?.options ?? [];
  const groups = (answers.jobs?.picked ?? []).map((id) => jobs.find((j) => j.id === id)?.group).filter(Boolean) as string[];
  if ((answers.jobs?.custom ?? []).length) groups.push("custom");
  return [...new Set(groups)];
}

export function visible(question: Question, answers: Answers, q: Questions | null): boolean {
  if (!question.show_if) return true;
  return Object.entries(question.show_if).some(([key, wanted]) => {
    const have = key === "job_group" ? jobGroups(q, answers) : answers[key]?.picked ?? [];
    return have.some((h) => wanted.includes(h));
  });
}

/** What's still missing before a step counts as done. */
export function stepProblem(step: number, d: Pick<Draft, "answers" | "picks">): string | null {
  const v = (id: string) => (d.answers[id]?.value ?? "").trim();
  if (step === 1) return v("name") ? null : "Tell Robin your name.";
  if (step === 2)
    return (d.answers.jobs?.picked?.length ?? 0) + (d.answers.jobs?.custom?.length ?? 0) > 0
      ? null
      : "Pick at least one thing you do.";
  if (step === 3) return d.picks.length ? null : "Pick at least one thing for Robin to do.";
  return null;
}

/** Answers plus each pick's details, ready to send to the server. */
export function finishPayload(d: Pick<Draft, "answers" | "picks" | "details">) {
  return { answers: d.answers, picks: d.picks.map((id) => ({ id, settings: d.details[id] ?? {} })) };
}
