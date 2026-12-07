// Shapes returned by the Autopilot server (autopilot/api.py).

export type SignIn = { provider: "phone" | "google" | string; subject: string; email?: string | null };

export type User = { id: string; plan: string; paid_until?: string | null; sign_ins: SignIn[] };

export type SignInResult = { user_id: string; new_account: boolean; token: string };

export type Approval = {
  id: string;
  tool: string;
  args: Record<string, unknown>;
  content_hash: string;
  deadline?: string | null;
  remind_at?: string | null;
  status: string;
};

export type RequestResult =
  | { id: string; status: "waiting_for_you"; prompt?: unknown }
  | { id: string; status: string; notices?: string[] };

export type Reminder = {
  id: number;
  text: string;
  due_at: string;
  status?: string;
};

export type Notification = {
  id: number;
  at: string;
  kind: "reminder" | "expired" | "approval_nudge" | string;
  ref?: string | null;
  text?: string;
  tool?: string;
  args?: Record<string, unknown>;
};

export type Usage = {
  month: string;
  budget_usd: number | null;
  spent_usd: number;
  by_model: Record<string, { calls: number; cost_usd: number }>;
};

export type ServerStatus = { ai: boolean; phone_sign_in: boolean; test_sign_in: boolean };

// ---- onboarding (Figma design, 6 Dec 2026) ----
export type Option = { id: string; label: string; group?: string };

export type QuestionType = "text" | "email" | "phone" | "birthday" | "date" | "single" | "multi" | "dropdown" | "search";

export type Question = {
  id: string;
  step?: number;
  label: string;
  help?: string;
  placeholder?: string;
  type: QuestionType;
  options?: Option[];
  other?: boolean;
  required?: boolean;
  /** Show only if one of these was picked; "job_group" means the group of a picked job. */
  show_if?: Record<string, string[]>;
  /** Follow-ups sharing a card title are shown together. */
  card?: string;
};

export type Answer = { picked?: string[]; other?: string; custom?: string[]; value?: string };
export type Answers = Record<string, Answer>;

export type Step = { step: number; title: string; purpose: string };

export type PlanInfo = { id: "free" | "pro" | "max"; name: string; price: string; per: string; month?: string; week?: string; items: string[] };

export type Questions = {
  steps: Step[];
  questions: Question[];
  popular_jobs: string[];
  categories: Record<string, string>;
  plans: PlanInfo[];
  plans_note: string;
};

export type CardTool = { capability: string; tool: string; sign_in: boolean; optional?: boolean; note?: string };

export type AutomateOption = {
  id: string;
  name: string;
  kind: "repetitive" | "scheduled";
  category: string;
  category_label: string;
  acts: "asks" | "runs" | "reminds" | "reads";
  acts_text: string;
  tools: CardTool[];
  plan: "free" | "pro" | "max";
  live: boolean;
  available_from: string;
  details: Question[];
  why: string;
};

export type AutomateList = { tags: string[]; options: AutomateOption[]; more: AutomateOption[] };

export type Analysis = {
  greeting: string;
  summary: string;
  take_on: string[];
  categories: Record<string, string[]>;
  goal: string | null;
  goal_deadline: string | null;
  tools: string[];
  suggested_plan: "free" | "pro" | "max";
  reason: string;
  plans: PlanInfo[];
  plans_note: string;
};

export type ActiveTask = {
  template_id: string;
  name: string;
  kind: string;
  acts: string;
  acts_text: string;
  category: string;
  category_label: string;
  settings: Answers;
  tools: CardTool[];
  try_it: string;
  status: "active" | "needs_plan" | "coming_soon";
  plan: "free" | "pro" | "max";
  available_from: string;
};

export type Onboarding = {
  answers: Answers;
  tasks: ActiveTask[];
  goal: null | { goal: string; deadline?: string; category: string; understood_as: string; tasks: string[]; check_in?: string; made_by: "ai" | "basic" };
  finished_at: string;
  apps: { name: string; connected: boolean }[];
  preferences: Record<string, string>;
  brief: { title: string; arrives: string; lines: { task: string; line: string }[]; wrap_up: string };
};

export type Plans = { plans: PlanInfo[]; note: string; payments_on: boolean };
