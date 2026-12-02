// Shapes returned by the Autopilot server (autopilot/api.py).

export type SignIn = { provider: "phone" | "google" | string; subject: string; email?: string | null };

export type User = { id: string; plan: string; sign_ins: SignIn[] };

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

// ---- onboarding (design doc: 8 steps) ----
export type Option = { id: string; label: string };

export type Question = {
  id: string;
  step?: number;
  label: string;
  help?: string;
  type: "multi" | "single";
  options: Option[];
  other: boolean;
  /** Show only if one of these options was picked in that question. */
  show_if?: Record<string, string[]>;
  /** Step 4: shown only if this category was kept. */
  category?: string;
};

export type Answer = { picked: string[]; other?: string; custom?: string[] };
export type Answers = Record<string, Answer>;

export type Step = { step: number; title: string; purpose: string };

export type Questions = {
  steps: Step[];
  questions: Question[];
  category_defaults: Record<string, string[]>;
  goal: { step: number; label: string; fields: { id: string; label: string; placeholder: string }[] };
};

export type CardTool = { capability: string; tool: string; sign_in: boolean; optional?: boolean; note?: string };

export type TaskCard = {
  id: string;
  name: string;
  kind: "repetitive" | "scheduled";
  category: string;
  acts: "asks" | "runs" | "reminds" | "reads";
  acts_text: string;
  tools: CardTool[];
  missing: string;
  plan: "free" | "paid";
  locked: boolean;
  live: boolean;
  available_from: string;
  preview: boolean;
  setup: Question[];
  reaches_others: boolean;
};

export type Recommendation = { tags: string[]; suggested: TaskCard[]; more: TaskCard[] };

export type ActiveTask = {
  template_id: string;
  name: string;
  kind: string;
  acts: string;
  acts_text: string;
  settings: Answers;
  tools: CardTool[];
  try_it: string;
};

export type Onboarding = {
  answers: Answers;
  tasks: ActiveTask[];
  goal: null | { goal: string; deadline?: string; category: string; understood_as: string; tasks: string[]; made_by: "ai" | "basic" };
  finished_at: string;
  brief: { title: string; arrives: string; lines: { task: string; line: string }[]; wrap_up: string };
};
