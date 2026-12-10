import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

import { formatCompact, formatQty, weekLabel } from "../lib/format";
import type { TrendPoint } from "../lib/types";

export default function OverviewTrendChart({ trend }: { trend: TrendPoint[] }) {
  return (
    <ResponsiveContainer width="100%" height="100%">
      <BarChart data={trend} margin={{ top: 8, right: 4, left: -14, bottom: 0 }}>
        <CartesianGrid vertical={false} stroke="#e7e2d6" />
        <XAxis
          dataKey="week"
          tickFormatter={weekLabel}
          tick={{ fontSize: 10, fill: "#7c8595" }}
          axisLine={false}
          tickLine={false}
        />
        <YAxis
          tickFormatter={(value) => formatCompact(Number(value))}
          tick={{ fontSize: 10, fill: "#7c8595" }}
          axisLine={false}
          tickLine={false}
        />
        <Tooltip
          formatter={(value) => [formatQty(Number(value)), "PO qty"]}
          labelFormatter={(label) => weekLabel(String(label))}
          contentStyle={{
            borderRadius: 10,
            borderColor: "#e2ddd2",
            fontSize: 12,
            boxShadow: "0 10px 30px -18px rgba(23,21,15,0.35)",
          }}
          cursor={{ fill: "rgba(23,21,15,0.04)" }}
          isAnimationActive={false}
        />
        <Bar dataKey="qty" radius={[4, 4, 0, 0]} isAnimationActive={false}>
          {trend.map((point) => (
            <Cell key={point.week} fill={point.overdue ? "#e11d48" : "#26241f"} />
          ))}
        </Bar>
      </BarChart>
    </ResponsiveContainer>
  );
}
