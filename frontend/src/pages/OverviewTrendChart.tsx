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

/** Which trend column the bars read. The page owns the toggle. */
export type TrendMetric = "qty" | "orders";

const METRIC_LABEL: Record<TrendMetric, string> = { qty: "PO qty", orders: "Orders" };

export default function OverviewTrendChart({
  trend,
  metric = "qty",
}: {
  trend: TrendPoint[];
  metric?: TrendMetric;
}) {
  return (
    <ResponsiveContainer width="100%" height="100%">
      <BarChart data={trend} margin={{ top: 8, right: 4, left: -14, bottom: 0 }}>
        <CartesianGrid vertical={false} stroke="#e6e2f5" />
        <XAxis
          dataKey="week"
          tickFormatter={weekLabel}
          tick={{ fontSize: 10, fill: "#7a76a0" }}
          axisLine={false}
          tickLine={false}
        />
        <YAxis
          tickFormatter={(value) => formatCompact(Number(value))}
          tick={{ fontSize: 10, fill: "#7a76a0" }}
          axisLine={false}
          tickLine={false}
          allowDecimals={false}
        />
        <Tooltip
          formatter={(value) => [formatQty(Number(value)), METRIC_LABEL[metric]]}
          labelFormatter={(label, payload) => {
            const point = payload?.[0]?.payload as TrendPoint | undefined;
            const week = weekLabel(String(label));
            if (!point) return week;
            return `${week} · ${formatQty(point.qty)} pcs · ${formatQty(point.orders)} orders`;
          }}
          contentStyle={{
            borderRadius: 10,
            borderColor: "#ddd6f5",
            fontSize: 12,
            boxShadow: "0 10px 30px -16px rgba(70,45,180,0.4)",
          }}
          cursor={{ fill: "rgba(109,74,255,0.07)" }}
          isAnimationActive={false}
        />
        <Bar dataKey={metric} radius={[4, 4, 0, 0]} isAnimationActive={false}>
          {trend.map((point) => (
            <Cell key={point.week} fill={point.overdue ? "#f43f5e" : "#7c55ff"} />
          ))}
        </Bar>
      </BarChart>
    </ResponsiveContainer>
  );
}
