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

export type ConnectorStatus = "ready" | "test" | "coming";

export type Connector = { id: string; name: string; does?: string; status: ConnectorStatus };

export type TaskPlan = {
  task: string;
  kind: "reminder" | "scheduled" | "delegated" | "suggestion";
  connectors: Connector[];
  why: string;
  first_step: string;
};

export type Setup = {
  about: string;
  tasks: string[];
  summary: string;
  plan: TaskPlan[];
  /** "ai" when Claude picked the tools, "basic" when keyword matching stood in. */
  made_by: "ai" | "basic";
  at: string;
};

export type ServerStatus = { ai: boolean; phone_sign_in: boolean; test_sign_in: boolean };
