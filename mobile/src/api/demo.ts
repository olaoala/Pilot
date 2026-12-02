// Sample-data mode: lets someone tap through the whole app without signing in.
// Everything lives in memory on the phone; nothing reaches the server and nothing is sent.
import type { Client } from "./client";
import type { Approval, Connector, Notification, Reminder, RequestResult, Setup, TaskPlan } from "./types";

export const DEMO_TOKEN = "demo";

let nextId = 100;
const hours = (h: number) => new Date(Date.now() + h * 3600_000).toISOString();
const fakeHash = () => `demo_${nextId++}`;

let approvals: Approval[] = [];
let reminders: Reminder[] = [];
let notifications: Notification[] = [];
let setup: Setup | null = null;

const CONNECTORS: (Connector & { words: string[] })[] = [
  { id: "reminders", name: "Reminders", status: "ready", words: ["remind", "every", "daily", "weekly", "pay", "bill"] },
  { id: "email", name: "Email", status: "test", words: ["email", "mail", "reply", "invoice", "client", "follow up"] },
  { id: "calendar", name: "Calendar", status: "test", words: ["meeting", "calendar", "schedule", "book", "appointment"] },
  { id: "whatsapp", name: "WhatsApp Business", status: "coming", words: ["whatsapp", "customer", "order"] },
  { id: "sms", name: "Text messages", status: "coming", words: ["text ", "sms"] },
  { id: "calls", name: "Phone calls", status: "coming", words: ["call ", "phone"] },
];

function samplePlan(task: string): TaskPlan {
  const t = ` ${task.toLowerCase()} `;
  const picked = CONNECTORS.filter((c) => c.words.some((w) => t.includes(w)));
  const connectors = (picked.length ? picked : [CONNECTORS[1]]).map(({ words: _w, ...c }) => c);
  const kind = /every|daily|weekly|monthly/.test(t) ? "scheduled" : /remind/.test(t) ? "reminder" : "delegated";
  return {
    task,
    kind,
    connectors,
    why: `Matched words in your task to ${connectors.map((c) => c.name).join(", ")}.`,
    first_step: kind === "delegated" ? task : "",
  };
}

function reset() {
  approvals = [
    {
      id: "demo_1",
      tool: "send_email",
      args: {
        to: "tunde@example.com",
        subject: "Confirming Friday 2pm",
        body: "Hi Tunde,\n\nJust confirming our meeting on Friday at 2pm. See you then.\n\nAjoke",
      },
      content_hash: fakeHash(),
      deadline: hours(30),
      remind_at: null,
      status: "pending",
    },
    {
      id: "demo_2",
      tool: "send_email",
      args: {
        to: "landlord@example.com",
        subject: "Rent receipt for November",
        body: "Good afternoon,\n\nCould you please send the receipt for November's rent when you have a moment?\n\nThank you,\nAjoke",
      },
      content_hash: fakeHash(),
      deadline: hours(48),
      remind_at: null,
      status: "pending",
    },
  ];
  reminders = [
    { id: 1, text: "Call the tailor about the aso ebi", due_at: hours(3), status: "scheduled" },
    { id: 2, text: "Pay NEPA bill", due_at: hours(-20), status: "sent" },
  ];
  setup = null;
  notifications = [
    { id: 1, at: hours(-20), kind: "reminder", text: "Pay NEPA bill" },
    {
      id: 2,
      at: hours(-2),
      kind: "approval_nudge",
      ref: "demo_1",
      tool: "send_email",
      args: { to: "tunde@example.com" },
    },
  ];
}
reset();

const wait = () => new Promise((r) => setTimeout(r, 300));

/** Turns a request into a believable sample draft, so the approval flow can be tried. */
function sampleDraft(instruction: string): Approval {
  const name = instruction.match(/\b(?:email|tell|ask|remind|message)\s+([A-Z][a-z]+)/)?.[1] ?? "them";
  return {
    id: `demo_${nextId++}`,
    tool: "send_email",
    args: {
      to: `${name.toLowerCase()}@example.com`,
      subject: instruction.length > 60 ? `${instruction.slice(0, 57)}...` : instruction,
      body: `Hi ${name === "them" ? "there" : name},\n\n${instruction.replace(/^\w+\s+\w+\s+(to\s+)?/i, "I wanted to ")}.\n\nThanks,\nAjoke\n\n(This is a sample draft. Real drafts are written by the AI once it's switched on.)`,
    },
    content_hash: fakeHash(),
    deadline: hours(48),
    remind_at: null,
    status: "pending",
  };
}

export function demoClient(): Client {
  return {
    me: async () => ({ id: "demo", plan: "free", sign_ins: [{ provider: "sample", subject: "Sample data" }] }),
    usage: async () => ({ month: "", budget_usd: 2, spent_usd: 0.14, by_model: {} }),
    signOut: async () => {
      reset();
      return {};
    },
    approvals: async () => {
      await wait();
      return approvals.map((a) => ({ ...a }));
    },
    decide: async (id, decision) => {
      await wait();
      const a = approvals.find((x) => x.id === id);
      if (!a) throw new Error("This draft is no longer waiting.");
      switch (decision.action) {
        case "approve":
          if (decision.content_hash !== a.content_hash) throw new Error("The draft changed. Please review it again.");
          approvals = approvals.filter((x) => x.id !== id);
          return { id, status: "sent" };
        case "reject":
          approvals = approvals.filter((x) => x.id !== id);
          return { id, status: "rejected" };
        case "delay":
          a.status = "delayed";
          a.remind_at = decision.until;
          return { id, status: "delayed" };
        case "edit":
          a.args = { ...a.args, ...decision.args };
          a.content_hash = fakeHash();
          return { id, status: "waiting_for_you" };
      }
    },
    request: async (instruction): Promise<RequestResult> => {
      await wait();
      const draft = sampleDraft(instruction);
      approvals = [draft, ...approvals];
      return { id: draft.id, status: "waiting_for_you" };
    },
    reminders: async () => {
      await wait();
      return [...reminders].sort((a, b) => a.due_at.localeCompare(b.due_at));
    },
    addReminder: async (text, due_at) => {
      await wait();
      if (reminders.filter((r) => r.status === "scheduled").length >= 5) {
        throw new Error("Your plan allows 5 active reminders.");
      }
      const r: Reminder = { id: nextId++, text, due_at, status: "scheduled" };
      reminders.push(r);
      return r;
    },
    notifications: async () => {
      await wait();
      return [...notifications];
    },
    getSetup: async () => setup,
    saveSetup: async (about, tasks) => {
      await wait();
      if (tasks.length > 3) throw new Error("Your plan allows 3 tasks.");
      setup = {
        about,
        tasks,
        summary: "Sample data: here's a first guess at the tools for your tasks.",
        plan: tasks.map(samplePlan),
        made_by: "basic",
        at: new Date().toISOString(),
      };
      return setup;
    },
    status: async () => ({ ai: false, phone_sign_in: false, test_sign_in: false }),
  };
}
