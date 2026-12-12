import { useDeferredValue, useState } from "react";
import { Link } from "react-router-dom";

import { useFactoryPlan } from "../api/hooks";
import {
  EmptyState,
  ErrorNote,
  KpiCard,
  Loading,
  PageHeader,
  Panel,
  Pill,
} from "../components/ui";
import { formatDate, formatQty } from "../lib/format";
import { RefreshButton } from "../components/ui";

function readinessTone(value: string): "good" | "warn" | "neutral" {
  const code = (value || "").trim().toUpperCase();
  if (!code || code === "NA" || code === "N/A" || code === "-") return "neutral";
  if (["R", "RS", "READY", "OK", "REC", "RECEIVED", "YES"].includes(code)) return "good";
  return "warn";
}

export default function FactoryPlan() {
  const [unit, setUnit] = useState("");
  const [buyer, setBuyer] = useState("");
  const [search, setSearch] = useState("");
  const deferredSearch = useDeferredValue(search);

  const plan = useFactoryPlan({
    unit: unit || undefined,
    buyer: buyer || undefined,
    search: deferredSearch || undefined,
  });

  const data = plan.data;

  return (
    <>
      <PageHeader
        title="Factory plan"
        subtitle="Unit & line-by-line stitching, finishing and filling schedule from OVER ALL FACTORY PLAN."
        actions={
          <>
            <Link to="/uploads" className="btn-secondary">
              Upload factory plan
            </Link>
            <RefreshButton onRefresh={() => void plan.refetch()} />
          </>
        }
      />

      {plan.isLoading ? (
        <Loading label="Loading factory plan" />
      ) : plan.error ? (
        <ErrorNote error={plan.error} />
      ) : !data?.table_ready ? (
        <EmptyState
          title="Factory plan table not created in Supabase yet"
          hint="Run backend/sql/schema.sql in the Supabase SQL Editor to create fact_factory_plan, then upload OVER ALL FACTORY PLAN.xlsb under Data in."
        />
      ) : !data.total_rows && !unit && !buyer && !search ? (
        <EmptyState
          title="No factory plan loaded yet"
          hint="Upload OVER ALL FACTORY PLAN.xlsb under Data in (browser mode) to populate all unit and line schedules."
        />
      ) : (
        <>
          <div className="mb-3 flex flex-wrap items-center gap-2 border border-line bg-white px-3 py-2">
            <select
              value={unit}
              onChange={(e) => setUnit(e.target.value)}
              className="border border-line bg-white px-2.5 py-1.5 text-xs outline-none focus:border-amber-500"
            >
              <option value="">All units ({data.units.length})</option>
              {data.units.map((u) => (
                <option key={u} value={u}>
                  {u}
                </option>
              ))}
            </select>

            <select
              value={buyer}
              onChange={(e) => setBuyer(e.target.value)}
              className="border border-line bg-white px-2.5 py-1.5 text-xs outline-none focus:border-amber-500"
            >
              <option value="">All buyers ({data.buyers.length})</option>
              {data.buyers.map((b) => (
                <option key={b} value={b}>
                  {b}
                </option>
              ))}
            </select>

            <input
              type="search"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Filter order, design, product, line..."
              className="min-w-[14rem] flex-1 border border-line px-2.5 py-1.5 text-xs outline-none focus:border-amber-500"
            />

            {(unit || buyer || search) && (
              <button
                type="button"
                onClick={() => {
                  setUnit("");
                  setBuyer("");
                  setSearch("");
                }}
                className="btn-secondary"
              >
                Clear
              </button>
            )}
          </div>

          <div className="grid grid-cols-2 gap-2 md:grid-cols-3 xl:grid-cols-6">
            <KpiCard
              label="Units / Lines"
              value={`${data.kpis.units} / ${data.kpis.lines}`}
              hint={`${formatQty(data.kpis.rows)} plan rows`}
            />
            <KpiCard label="Planned qty" value={formatQty(data.kpis.planned_qty)} />
            <KpiCard
              label="Daily target"
              value={formatQty(data.kpis.daily_target)}
              hint={`${formatQty(data.kpis.operators)} operators`}
            />
            <KpiCard
              label="YD ready"
              value={formatQty(data.kpis.yd_ready)}
              hint={`${formatQty(data.kpis.yd_pending)} pending`}
              tone={data.kpis.yd_pending ? "warn" : "good"}
            />
            <KpiCard
              label="FDFP ready"
              value={formatQty(data.kpis.fdfp_ready)}
              hint={`${formatQty(data.kpis.fdfp_pending)} pending`}
              tone={data.kpis.fdfp_pending ? "warn" : "good"}
            />
            <KpiCard
              label="Trims ready"
              value={formatQty(data.kpis.trims_ready)}
              hint={`${formatQty(data.kpis.trims_pending)} pending`}
              tone={data.kpis.trims_pending ? "warn" : "good"}
            />
          </div>

          <div className="mt-3 grid gap-3">
            <Panel
              flush
              title="Unit summary"
              subtitle="Click a unit to filter the line schedule below"
            >
              <div className="max-h-[40vh] overflow-auto">
                <table className="table-base">
                  <thead className="sticky top-0 bg-slate-50">
                    <tr>
                      <th>Unit</th>
                      <th className="text-right">Lines</th>
                      <th className="text-right">Rows</th>
                      <th className="text-right">Planned qty</th>
                      <th className="text-right">Daily target</th>
                      <th className="text-right">YD R</th>
                      <th className="text-right">FDFP R</th>
                      <th className="text-right">Trims R</th>
                    </tr>
                  </thead>
                  <tbody>
                    {data.unit_summary.map((item) => (
                      <tr
                        key={item.unit}
                        onClick={() => setUnit(unit === item.unit ? "" : item.unit)}
                        className={`cursor-pointer ${
                          unit === item.unit ? "bg-amber-50" : ""
                        }`}
                      >
                        <td className="font-semibold">{item.unit}</td>
                        <td className="num text-right">{formatQty(item.lines)}</td>
                        <td className="num text-right">{formatQty(item.rows)}</td>
                        <td className="num text-right">{formatQty(item.qty)}</td>
                        <td className="num text-right">{formatQty(item.target)}</td>
                        <td className="num text-right">{formatQty(item.yd_ready)}</td>
                        <td className="num text-right">{formatQty(item.fdfp_ready)}</td>
                        <td className="num text-right">{formatQty(item.trims_ready)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </Panel>

            <Panel
              flush
              title="Line-by-line schedule"
              subtitle={`Showing ${data.rows.length} of ${formatQty(data.total_rows)} rows`}
            >
              <div className="max-h-[60vh] overflow-auto">
                <table className="table-base">
                  <thead className="sticky top-0 bg-slate-50">
                    <tr>
                      <th>Unit</th>
                      <th>Line</th>
                      <th>Date</th>
                      <th>Buyer</th>
                      <th>Order</th>
                      <th>Design / Product</th>
                      <th>YD</th>
                      <th>FDFP</th>
                      <th>Trims</th>
                      <th className="text-right">Qty</th>
                      <th className="text-right">SAM</th>
                      <th className="text-right">Ops</th>
                      <th className="text-right">Target</th>
                    </tr>
                  </thead>
                  <tbody>
                    {data.rows.map((row) => (
                      <tr key={row.id}>
                        <td className="font-medium">{row.unit || "—"}</td>
                        <td className="font-mono text-[11px]">{row.line || "—"}</td>
                        <td className="font-mono text-[11px]">{formatDate(row.plan_date)}</td>
                        <td>{row.buyer || "—"}</td>
                        <td className="font-mono text-[11px]">
                          {row.order_key ? (
                            <Link
                              to={`/orders/${encodeURIComponent(row.order_key)}`}
                              className="text-amber-700 hover:underline"
                            >
                              {row.order_no || row.order_key}
                            </Link>
                          ) : (
                            row.order_no || "—"
                          )}
                        </td>
                        <td className="max-w-[16rem] truncate" title={`${row.design_no} ${row.product}`}>
                          {[row.design_no, row.product].filter(Boolean).join(" · ") || "—"}
                        </td>
                        <td>
                          {row.yd_status ? (
                            <Pill tone={readinessTone(row.yd_status)}>{row.yd_status}</Pill>
                          ) : (
                            "—"
                          )}
                        </td>
                        <td>
                          {row.fdfp_status ? (
                            <Pill tone={readinessTone(row.fdfp_status)}>{row.fdfp_status}</Pill>
                          ) : (
                            "—"
                          )}
                        </td>
                        <td>
                          {row.trims_status ? (
                            <Pill tone={readinessTone(row.trims_status)}>{row.trims_status}</Pill>
                          ) : (
                            "—"
                          )}
                        </td>
                        <td className="num text-right">{formatQty(row.qty)}</td>
                        <td className="num text-right">{row.sam ? row.sam.toFixed(1) : "—"}</td>
                        <td className="num text-right">{row.operators ? formatQty(row.operators) : "—"}</td>
                        <td className="num text-right">{row.target_qty ? formatQty(row.target_qty) : "—"}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </Panel>
          </div>
        </>
      )}
    </>
  );
}
