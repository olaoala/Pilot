import type { Approval } from "../api/types";

/** Human words for what a draft will do. New tools (texts, calls, follow-ups) add a line here. */
export function describe(a: Pick<Approval, "tool" | "args">): { headline: string; detail: string } {
  const args = a.args as Record<string, string | undefined>;
  switch (a.tool) {
    case "send_email":
      return { headline: `Email to ${args.to ?? "someone"}`, detail: args.subject ?? "" };
    default:
      return { headline: a.tool.replace(/_/g, " "), detail: "" };
  }
}
