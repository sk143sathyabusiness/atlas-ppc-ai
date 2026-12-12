import {
  Area,
  AreaChart,
  CartesianGrid,
  Legend,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

import { formatQty } from "../lib/format";
import { last7DaysBySeverity } from "../lib/insights";
import type { QueryRow } from "../lib/types";

const COLORS = { Low: "#94a3b8", Normal: "#26241f", High: "#d97706", Critical: "#e11d48" } as const;

export default function QueryVolumeChart({ queries }: { queries: QueryRow[] }) {
  const data = last7DaysBySeverity(queries);
  return (
    <ResponsiveContainer width="100%" height="100%">
      <AreaChart data={data} margin={{ top: 8, right: 4, left: -18, bottom: 0 }}>
        <CartesianGrid vertical={false} stroke="#e7e2d6" />
        <XAxis dataKey="label" tick={{ fontSize: 10, fill: "#7c8595" }} axisLine={false} tickLine={false} />
        <YAxis allowDecimals={false} tick={{ fontSize: 10, fill: "#7c8595" }} axisLine={false} tickLine={false} />
        <Tooltip
          formatter={(value, name) => [formatQty(Number(value)), String(name)]}
          labelFormatter={(_label, payload) => (payload?.[0]?.payload?.day ? String(payload[0].payload.day) : "")}
          contentStyle={{
            borderRadius: 10,
            borderColor: "#e2ddd2",
            fontSize: 12,
            boxShadow: "0 10px 30px -18px rgba(23,21,15,0.35)",
          }}
          isAnimationActive={false}
        />
        <Legend wrapperStyle={{ fontSize: 11 }} />
        {(Object.keys(COLORS) as Array<keyof typeof COLORS>).map((severity) => (
          <Area
            key={severity}
            type="monotone"
            dataKey={severity}
            stackId="1"
            stroke={COLORS[severity]}
            fill={COLORS[severity]}
            fillOpacity={0.28}
            isAnimationActive={false}
          />
        ))}
      </AreaChart>
    </ResponsiveContainer>
  );
}
