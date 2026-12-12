import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

import { formatQty } from "../lib/format";
import type { Task } from "../lib/types";

export default function TnaOverdueChart({ tasks }: { tasks: Task[] }) {
  const counts = new Map<string, { process: string; overdue: number; pending: number; completed: number }>();
  for (const task of tasks) {
    const process = task.assigned_process || "—";
    const row = counts.get(process) ?? { process, overdue: 0, pending: 0, completed: 0 };
    if (task.status === "Completed") row.completed += 1;
    else if (task.is_overdue) row.overdue += 1;
    else row.pending += 1;
    counts.set(process, row);
  }
  const data = [...counts.values()].sort((a, b) => b.overdue - a.overdue || b.pending - a.pending);
  if (!data.length) return <p className="text-xs text-slate-500">No tasks in this view.</p>;
  return (
    <div className="h-56">
      <ResponsiveContainer width="100%" height="100%">
        <BarChart data={data} margin={{ top: 8, right: 4, left: -14, bottom: 0 }}>
          <CartesianGrid vertical={false} stroke="#e7e2d6" />
          <XAxis dataKey="process" tick={{ fontSize: 10, fill: "#7c8595" }} axisLine={false} tickLine={false} interval={0} angle={-18} textAnchor="end" height={48} />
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
          <Bar dataKey="overdue" name="Overdue (delayed)" stackId="a" fill="#e11d48" isAnimationActive={false} />
          <Bar dataKey="pending" name="Pending" stackId="a" fill="#d97706" isAnimationActive={false} />
          <Bar dataKey="completed" name="Completed on time" stackId="a" fill="#059669" radius={[4, 4, 0, 0]} isAnimationActive={false} />
        </BarChart>
      </ResponsiveContainer>
    </div>
  );
}
