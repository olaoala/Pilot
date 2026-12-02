/** Small date helpers for quick-pick times. All times are the phone's local time. */

export function inHours(h: number, from = new Date()): Date {
  return new Date(from.getTime() + h * 3600_000);
}

/** Today at `hour`:00, or tomorrow if that has passed. */
export function nextAt(hour: number, from = new Date()): Date {
  const d = new Date(from);
  d.setHours(hour, 0, 0, 0);
  if (d <= from) d.setDate(d.getDate() + 1);
  return d;
}

export function tomorrowAt(hour: number, from = new Date()): Date {
  const d = new Date(from);
  d.setDate(d.getDate() + 1);
  d.setHours(hour, 0, 0, 0);
  return d;
}

export function friendly(iso: string | null | undefined): string {
  if (!iso) return "";
  const d = new Date(iso);
  if (isNaN(d.getTime())) return iso;
  const now = new Date();
  const sameDay = d.toDateString() === now.toDateString();
  const tomorrow = d.toDateString() === tomorrowAt(0, now).toDateString();
  const time = d.toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });
  if (sameDay) return `today ${time}`;
  if (tomorrow) return `tomorrow ${time}`;
  return `${d.toLocaleDateString([], { weekday: "short", day: "numeric", month: "short" })} ${time}`;
}

export type QuickTime = { label: string; at: () => Date };

export const QUICK_TIMES: QuickTime[] = [
  { label: "In 1 hour", at: () => inHours(1) },
  { label: "This evening", at: () => nextAt(18) },
  { label: "Tomorrow 9am", at: () => tomorrowAt(9) },
];
