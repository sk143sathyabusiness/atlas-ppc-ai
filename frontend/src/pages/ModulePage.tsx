import { useModule } from "../api/hooks";
import { KpiCard, PageHeader, Panel, RefreshButton } from "../components/ui";

const TONE_MAP = {
  good: "good",
  warn: "warn",
  bad: "bad",
  default: "default",
} as const;

export default function ModulePage({ name }: { name: string }) {
  const module = useModule(name);
  const data = module.data;

  if (module.isLoading) {
    return (
      <div>
        <PageHeader title="Loading…" />
        <Panel>
          <p className="py-10 text-center text-[12px] text-slate-500">Building dashboard…</p>
        </Panel>
      </div>
    );
  }

  if (module.isError || !data) {
    return (
      <div>
        <PageHeader title="Dashboard unavailable" />
        <Panel>
          <div className="px-4 py-10 text-center">
            <p className="mx-auto max-w-[52ch] text-[12px] leading-relaxed text-rose-700">
              {(module.error as Error)?.message ?? "The API did not return this dashboard."}
            </p>
            <button
              type="button"
              onClick={() => void module.refetch()}
              className="mt-3 rounded-lg border border-rose-300 bg-white px-4 py-1.5 text-[11px] font-semibold text-rose-700 transition-colors hover:bg-rose-100"
            >
              Retry
            </button>
          </div>
        </Panel>
      </div>
    );
  }

  return (
    <div>
      <PageHeader
        title={data.title}
        subtitle={`${data.subtitle} · built ${data.generated_at.replace("T", " ")}`}
        actions={
          <RefreshButton onRefresh={() => void module.refetch()} />
        }
      />

      <div className="mb-3 grid grid-cols-2 gap-2 md:grid-cols-5">
        {data.kpis.map((kpi) => (
          <KpiCard
            key={kpi.label}
            label={kpi.label}
            value={kpi.value}
            hint={kpi.hint ?? undefined}
            tone={TONE_MAP[(kpi.tone ?? "default") as keyof typeof TONE_MAP]}
          />
        ))}
      </div>

      {data.series.map((series) => {
        const max = Math.max(100, ...series.points.map((point) => point.value));
        return (
          <Panel key={series.title} title={series.title} className="mb-3">
            {series.points.length ? (
              <div className="space-y-1">
                {series.points.map((point) => (
                  <div key={point.label} className="grid grid-cols-[7rem_1fr_4rem] items-center gap-2">
                    <span className="truncate text-[11px] text-slate-600">{point.label}</span>
                    <span className="h-2.5 bg-slate-100">
                      <span
                        className="block h-2.5 bg-slate-700"
                        style={{ width: `${Math.min(100, (point.value / max) * 100)}%` }}
                      />
                    </span>
                    <span className="text-right font-mono text-[11px] tabular-nums text-slate-700">
                      {point.value}%
                    </span>
                  </div>
                ))}
              </div>
            ) : (
              <p className="py-4 text-[12px] text-slate-500">No completed rows with both dates yet.</p>
            )}
          </Panel>
        );
      })}

      {data.tables.map((table) => (
        <Panel key={table.title} title={table.title} className="mb-3" flush>
          <div className="max-h-[55vh] overflow-auto">
            <table className="w-full border-collapse text-[12px]">
              <thead className="sticky top-0 bg-slate-50 text-left">
                <tr className="border-b border-line text-[10px] uppercase tracking-[0.07em] text-slate-500">
                  {table.columns.map((column) => (
                    <th
                      key={column.key}
                      className={`px-2.5 py-2 font-semibold ${column.align === "right" ? "text-right" : ""}`}
                    >
                      {column.label}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {table.rows.map((row, index) => (
                  <tr key={index} className="border-b border-line/70 hover:bg-slate-50">
                    {table.columns.map((column) => (
                      <td
                        key={column.key}
                        className={`px-2.5 py-1.5 ${
                          column.align === "right"
                            ? "text-right font-mono tabular-nums text-slate-700"
                            : "text-slate-700"
                        }`}
                      >
                        {String(row[column.key] ?? "—")}
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
            {!table.rows.length ? (
              <p className="px-3 py-8 text-center text-[12px] text-slate-500">
                No rows for this table yet. Upload the matching workbook under Data in.
              </p>
            ) : null}
          </div>
        </Panel>
      ))}

      {data.notes.length ? (
        <Panel title="Notes" className="mb-3">
          <ul className="space-y-1 text-[11px] text-slate-600">
            {data.notes.map((note) => (
              <li key={note}>· {note}</li>
            ))}
          </ul>
        </Panel>
      ) : null}
    </div>
  );
}
