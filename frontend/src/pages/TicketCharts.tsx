import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Legend,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

import { formatQty } from "../lib/format";
import type { TicketRow, TicketStatus } from "../lib/types";

const STATUS_COLORS: Record<TicketStatus, string> = {
  Open: "#d97706",
  "In Progress": "#0284c7",
  Escalated: "#e11d48",
  Resolved: "#059669",
  Closed: "#94a3b8",
};

export function TicketStatusDonut({ tickets }: { tickets: TicketRow[] }) {
  const counts = new Map<TicketStatus, number>();
  for (const ticket of tickets) counts.set(ticket.status, (counts.get(ticket.status) ?? 0) + 1);
  const data = (Object.keys(STATUS_COLORS) as TicketStatus[])
    .map((status) => ({ status, value: counts.get(status) ?? 0 }))
    .filter((row) => row.value > 0);
  if (!data.length) return <p className="text-xs text-slate-500">No tickets in this view.</p>;
  return (
    <div className="h-56">
      <ResponsiveContainer width="100%" height="100%">
        <PieChart>
          <Tooltip
            formatter={(value, name) => [formatQty(Number(value)), String(name)]}
            contentStyle={{
              borderRadius: 10,
              borderColor: "#e2ddd2",
              fontSize: 12,
              boxShadow: "0 10px 30px -18px rgba(23,21,15,0.35)",
            }}
            isAnimationActive={false}
          />
          <Legend wrapperStyle={{ fontSize: 11 }} />
          <Pie data={data} dataKey="value" nameKey="status" innerRadius="58%" outerRadius="82%" paddingAngle={2} isAnimationActive={false}>
            {data.map((row) => (
              <Cell key={row.status} fill={STATUS_COLORS[row.status]} />
            ))}
          </Pie>
        </PieChart>
      </ResponsiveContainer>
    </div>
  );
}

export function TicketsByDepartmentBar({ tickets }: { tickets: TicketRow[] }) {
  const counts = new Map<string, { department: string; open: number; overdue: number }>();
  for (const ticket of tickets) {
    const department = ticket.to_department || "—";
    const row = counts.get(department) ?? { department, open: 0, overdue: 0 };
    if (ticket.is_open) row.open += 1;
    if (ticket.deadline_state === "overdue") row.overdue += 1;
    counts.set(department, row);
  }
  const data = [...counts.values()].sort((a, b) => b.open - a.open);
  if (!data.length) return <p className="text-xs text-slate-500">No tickets in this view.</p>;
  return (
    <div className="h-56">
      <ResponsiveContainer width="100%" height="100%">
        <BarChart data={data} margin={{ top: 8, right: 4, left: -14, bottom: 0 }}>
          <CartesianGrid vertical={false} stroke="#e7e2d6" />
          <XAxis dataKey="department" tick={{ fontSize: 10, fill: "#7c8595" }} axisLine={false} tickLine={false} interval={0} angle={-18} textAnchor="end" height={48} />
          <YAxis allowDecimals={false} tick={{ fontSize: 10, fill: "#7c8595" }} axisLine={false} tickLine={false} />
          <Tooltip
            formatter={(value, name) => [formatQty(Number(value)), String(name)]}
            contentStyle={{
              borderRadius: 10,
              borderColor: "#e2ddd2",
              fontSize: 12,
              boxShadow: "0 10px 30px -18px rgba(23,21,15,0.35)",
            }}
            cursor={{ fill: "rgba(23,21,15,0.04)" }}
            isAnimationActive={false}
          />
          <Legend wrapperStyle={{ fontSize: 11 }} />
          <Bar dataKey="open" name="Open" stackId="a" fill="#26241f" radius={[0, 0, 0, 0]} isAnimationActive={false} />
          <Bar dataKey="overdue" name="Overdue" stackId="a" fill="#e11d48" radius={[4, 4, 0, 0]} isAnimationActive={false} />
        </BarChart>
      </ResponsiveContainer>
    </div>
  );
}
