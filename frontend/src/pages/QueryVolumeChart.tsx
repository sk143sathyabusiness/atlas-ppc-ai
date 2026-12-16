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

const COLORS = { Low: "#22d3ee", Normal: "#7c55ff", High: "#f59e0b", Critical: "#f43f5e" } as const;

export default function QueryVolumeChart({ queries }: { queries: QueryRow[] }) {
  const data = last7DaysBySeverity(queries);
  return (
    <ResponsiveContainer width="100%" height="100%">
      <AreaChart data={data} margin={{ top: 8, right: 4, left: -18, bottom: 0 }}>
        <CartesianGrid vertical={false} stroke="#e6e2f5" />
        <XAxis dataKey="label" tick={{ fontSize: 10, fill: "#7a76a0" }} axisLine={false} tickLine={false} />
        <YAxis allowDecimals={false} tick={{ fontSize: 10, fill: "#7a76a0" }} axisLine={false} tickLine={false} />
        <Tooltip
          formatter={(value, name) => [formatQty(Number(value)), String(name)]}
          labelFormatter={(_label, payload) => (payload?.[0]?.payload?.day ? String(payload[0].payload.day) : "")}
          contentStyle={{
            borderRadius: 10,
            borderColor: "#ddd6f5",
            fontSize: 12,
            boxShadow: "0 10px 30px -16px rgba(70,45,180,0.4)",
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
