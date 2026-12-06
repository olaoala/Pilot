import { API_URL } from "../config";
import type {
  Approval,
  Notification,
  Reminder,
  RequestResult,
  Analysis,
  Answers,
  AutomateList,
  Onboarding,
  Plans,
  Questions,
  ServerStatus,
  SignInResult,
  Usage,
  User,
} from "./types";

/** An error the server explained. `message` is safe to show the person. */
export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

function explain(detail: unknown, status: number): string {
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail) && detail[0]?.msg) return String(detail[0].msg);
  if (status === 401) return "Please sign in again.";
  if (status >= 500) return "Something went wrong on our side. Please try again.";
  return "That didn't work. Please try again.";
}

export async function call<T>(
  path: string,
  options: { method?: string; body?: unknown; token?: string | null } = {},
): Promise<T> {
  const headers: Record<string, string> = { Accept: "application/json" };
  if (options.body !== undefined) headers["Content-Type"] = "application/json";
  if (options.token) headers.Authorization = `Bearer ${options.token}`;
  let res: Response;
  try {
    res = await fetch(`${API_URL}${path}`, {
      method: options.method ?? "GET",
      headers,
      body: options.body === undefined ? undefined : JSON.stringify(options.body),
    });
  } catch {
    throw new ApiError(0, "Can't reach Robin. Check your connection and try again.");
  }
  const text = await res.text();
  const data = text ? JSON.parse(text) : null;
  if (!res.ok) throw new ApiError(res.status, explain(data?.detail, res.status));
  return data as T;
}

/** Calls that need a signed-in person. Built from the session token. */
export function api(token: string | null) {
  const c = <T,>(path: string, method = "GET", body?: unknown) =>
    call<T>(path, { method, body, token });
  return {
    me: () => c<User>("/me"),
    usage: () => c<Usage>("/usage"),
    signOut: () => c<unknown>("/auth/sign-out", "POST"),
    approvals: () => c<Approval[]>("/approvals"),
    decide: (
      id: string,
      decision:
        | { action: "approve"; content_hash: string }
        | { action: "edit"; args: Record<string, unknown> }
        | { action: "reject" }
        | { action: "delay"; until: string },
    ) => c<unknown>(`/approvals/${encodeURIComponent(id)}`, "POST", decision),
    request: (instruction: string, context?: string) =>
      c<RequestResult>("/requests", "POST", { instruction, context: context || undefined }),
    reminders: () => c<Reminder[]>("/reminders"),
    addReminder: (text: string, due_at: string) =>
      c<Reminder>("/reminders", "POST", { text, due_at }),
    notifications: (after?: number) =>
      c<Notification[]>(`/notifications${after ? `?after=${after}` : ""}`),
    onboarding: () => c<Onboarding | null>("/onboarding"),
    finishOnboarding: (answers: Answers, picks: { id: string; settings: Answers }[]) =>
      c<Onboarding>("/onboarding/finish", "POST", { answers, picks }),
    checkout: (plan: "pro" | "max", period: "week" | "month", email?: string) =>
      c<{ reference: string; authorization_url: string }>("/billing/checkout", "POST", { plan, period, email }),
    verifyPayment: (reference: string) =>
      c<{ paid: boolean; plan: string }>(`/billing/verify/${encodeURIComponent(reference)}`),
    testUpgrade: (plan: "free" | "pro" | "max") => c<{ plan: string }>("/billing/test-upgrade", "POST", { plan }),
    status: () => call<ServerStatus>("/status"),
  };
}

export type Client = ReturnType<typeof api>;

/** Onboarding comes before sign-in, so these need no token. */
export const open = {
  questions: () => call<Questions>("/onboarding/questions"),
  automate: (answers: Answers) => call<AutomateList>("/onboarding/automate", { method: "POST", body: { answers } }),
  analyse: (answers: Answers, picks: string[]) =>
    call<Analysis>("/onboarding/analyse", { method: "POST", body: { answers, picks } }),
  plans: () => call<Plans>("/plans"),
};

/** Sign-in calls; these don't need a token. */
export const auth = {
  startPhone: (phone: string) => call<unknown>("/auth/phone/start", { method: "POST", body: { phone } }),
  verifyPhone: (phone: string, code: string) =>
    call<SignInResult>("/auth/phone/verify", { method: "POST", body: { phone, code } }),
  google: (id_token: string) =>
    call<SignInResult>("/auth/google", { method: "POST", body: { id_token } }),
  /** A throwaway test account; only works while test sign-in is switched on at the server. */
  guest: () => call<SignInResult>("/auth/guest", { method: "POST" }),
  status: () => call<ServerStatus>("/status"),
};
