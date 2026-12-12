import type { QueryRow, Task, TicketRow } from "./types";

export const PORTAL_OPEN_QUERY_CAP = 20;
export const QUERY_CAP_WARN_THRESHOLD = Math.ceil(PORTAL_OPEN_QUERY_CAP * 0.8);

export function startOfDay(value: Date): Date {
  const date = new Date(value);
  date.setHours(0, 0, 0, 0);
  return date;
}

export function daysUntil(iso: string | null | undefined, today = new Date()): number | null {
  if (!iso) return null;
  const due = new Date(`${iso.slice(0, 10)}T00:00:00`);
  if (Number.isNaN(due.getTime())) return null;
  return Math.round((startOfDay(due).getTime() - startOfDay(today).getTime()) / 86_400_000);
}

export type Prediction = { label: string; tone: "bad" | "warn" | "good" | "info" | "neutral" } | null;

export function ticketPrediction(ticket: TicketRow, today = new Date()): Prediction {
  if (ticket.status === "Resolved" || ticket.status === "Closed") return null;
  const days = daysUntil(ticket.deadline, today);
  if (days === null) return null;
  if (days < 0) return { label: `Predicted overdue · ${Math.abs(days)}d past`, tone: "bad" };
  if (days === 0) return { label: "Predicted overdue today", tone: "bad" };
  if (days <= 2) return { label: `At risk · due in ${days}d`, tone: "warn" };
  return null;
}

export function queryPrediction(query: QueryRow, today = new Date()): Prediction {
  if (query.status !== "Open") return null;
  const created = new Date(query.created_at);
  if (Number.isNaN(created.getTime())) return null;
  const ageDays = Math.floor((startOfDay(today).getTime() - startOfDay(created).getTime()) / 86_400_000);
  if (ageDays >= 2) return { label: `Likely missed SLA · open ${ageDays}d`, tone: "bad" };
  if (ageDays >= 1) return { label: "Awaiting acknowledgement · 1d", tone: "warn" };
  return null;
}

export function taskPrediction(task: Task, today = new Date()): Prediction {
  if (task.status === "Completed") return null;
  const days = daysUntil(task.due_at, today);
  if (days === null) return null;
  if (days < 0) return { label: `Predicted overdue · ${Math.abs(days)}d past`, tone: "bad" };
  if (days === 0) return { label: "Due today · at risk", tone: "warn" };
  if (days <= 2) return { label: `At risk · due in ${days}d`, tone: "warn" };
  return null;
}

export function worstPortalOrder(rows: QueryRow[]): { order: string; count: number } | null {
  const counts = new Map<string, number>();
  for (const row of rows) {
    if (row.status === "Resolved" || row.status === "Closed") continue;
    const key = (row.order_key || row.order_no || "").trim();
    if (!key) continue;
    counts.set(key, (counts.get(key) ?? 0) + 1);
  }
  let worst: { order: string; count: number } | null = null;
  for (const [order, count] of counts) {
    if (!worst || count > worst.count) worst = { order, count };
  }
  return worst && worst.count >= QUERY_CAP_WARN_THRESHOLD ? worst : null;
}

export interface SeverityDay {
  day: string;
  label: string;
  Low: number;
  Normal: number;
  High: number;
  Critical: number;
  total: number;
}

export function last7DaysBySeverity(rows: QueryRow[], today = new Date()): SeverityDay[] {
  const days: SeverityDay[] = [];
  for (let offset = 6; offset >= 0; offset -= 1) {
    const date = new Date(today);
    date.setDate(date.getDate() - offset);
    const iso = startOfDay(date).toISOString().slice(0, 10);
    days.push({
      day: iso,
      label: date.toLocaleDateString("en-GB", { weekday: "short" }),
      Low: 0,
      Normal: 0,
      High: 0,
      Critical: 0,
      total: 0,
    });
  }
  const byDay = new Map(days.map((day) => [day.day, day]));
  for (const row of rows) {
    const bucket = byDay.get((row.created_at || "").slice(0, 10));
    if (!bucket) continue;
    bucket[row.severity] += 1;
    bucket.total += 1;
  }
  return days;
}

export function forecastNextWeek(rows: QueryRow[], today = new Date()): number {
  const total = last7DaysBySeverity(rows, today).reduce((sum, day) => sum + day.total, 0);
  return total;
}
