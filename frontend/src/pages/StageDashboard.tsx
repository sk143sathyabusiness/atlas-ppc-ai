import { Link, useParams } from "react-router-dom";
import { useEffect, useState } from "react";

import { useStageRows, useStages } from "../api/hooks";
import {
  EmptyState,
  ErrorNote,
  KpiCard,
  Loading,
  PageHeader,
  Panel,
  Progress,
  TableWrap,
} from "../components/ui";
import { formatDate, formatPct, formatQty, slugToStage, stageLabel } from "../lib/format";
import {
  listViews,
  saveView,
  getViewFromUrl,
  applyViewToUrl,
  clearViewFromUrl,
} from "../lib/savedViews";
import { RefreshButton } from "../components/ui";

export default function StageDashboard() {
  const { source: slug = "" } = useParams();
  const source = slugToStage(slug);
  const [showSaveDialog, setShowSaveDialog] = useState(false);
  const [saveName, setSaveName] = useState("");
  const stages = useStages();
  const rows = useStageRows(source ?? "");

  // Restore view from URL param on mount
  useEffect(() => {
    const viewId = getViewFromUrl();
    if (viewId) {
      const view = listViews("stages").find((v) => v.id === viewId);
      if (view) {
        // Stage dashboard doesn't have many filter params, but we support the basics
      }
    }
  }, []);

  if (!source) {
    return (
      <>
        <PageHeader title="Stage dashboard" step="stages" />
        <EmptyState
          title="Unknown stage"
          hint="Open a stage from the Stage completion panel on the overview."
        />
      </>
    );
  }

  const stage = stages.data?.stages.find((item) => item.source === source);
  const savedViews = listViews("stages");

  const handleSaveView = () => {
    const view = saveView({
      name: saveName || `${stageLabel(source)} view ${new Date().toLocaleTimeString()}`,
      page: "stages",
      params: { source },
    });
    applyViewToUrl(view);
    setShowSaveDialog(false);
    setSaveName("");
  };

  return (
    <>
      <PageHeader
        title={`${stageLabel(source)} dashboard`}
        subtitle={
          stage
            ? `${formatQty(stage.rows)} rows across ${formatQty(stage.orders)} orders`
            : `Source: ${source}`
        }
        step="stages"
        source={`${stageLabel(source)} status workbook`}
        actions={
          <>
            <Link to="/" className="btn-secondary mr-2">
              Back to overview
            </Link>
            {savedViews.length > 0 ? (
              <select
                className="field w-auto"
                value={getViewFromUrl() || ""}
                onChange={(event) => {
                  const viewId = event.target.value;
                  if (viewId) {
                    const view = savedViews.find((v) => v.id === viewId);
                    if (view) {
                      applyViewToUrl(view);
                      window.location.reload();
                    }
                  } else {
                    clearViewFromUrl();
                  }
                }}
                aria-label="Saved views"
              >
                <option value="">Saved views…</option>
                {savedViews.map((v) => (
                  <option key={v.id} value={v.id}>
                    {v.name}
                  </option>
                ))}
              </select>
            ) : null}
            <button
              type="button"
              className="btn-secondary"
              onClick={() => {
                setSaveName("");
                setShowSaveDialog(true);
              }}
            >
              Save view
            </button>
            <RefreshButton onRefresh={() => void stages.refetch()} />
          </>
        }
      />

      {showSaveDialog && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-brand/40 p-4">
          <div className="w-full max-w-sm rounded-panel border border-line bg-paper p-4 shadow-drawer">
            <h3 className="font-semibold mb-3">Save current view</h3>
            <input
              className="field w-full mb-3"
              placeholder="View name"
              value={saveName}
              onChange={(event) => setSaveName(event.target.value)}
              autoFocus
            />
            <div className="flex justify-end gap-2">
              <button
                type="button"
                className="btn-secondary"
                onClick={() => setShowSaveDialog(false)}
              >
                Cancel
              </button>
              <button
                type="button"
                className="btn-primary"
                onClick={handleSaveView}
                disabled={!saveName.trim()}
              >
                Save
              </button>
            </div>
          </div>
        </div>
      )}

      {stages.isLoading ? (
        <Loading label="Loading stage summary" />
      ) : stages.error ? (
        <ErrorNote error={stages.error} />
      ) : stage ? (
        <>
          <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
            <KpiCard label="Orders" value={formatQty(stage.orders)} hint={`${formatQty(stage.rows)} rows`} />
            <KpiCard label="Ordered qty" value={formatQty(stage.ordered_qty)} />
            <KpiCard label="Delivered" value={formatQty(stage.delivered_qty)} tone="good" />
            <KpiCard
              label="Completion"
              value={formatPct(stage.completion_pct)}
              hint={`${formatQty(stage.balance_qty)} balance`}
              tone={stage.completion_pct >= 75 ? "good" : stage.completion_pct >= 40 ? "warn" : "bad"}
            />
          </div>
          <div className="card mt-4 px-4 py-3">
            <Progress value={stage.completion_pct} showLabel />
          </div>
        </>
      ) : (
        <EmptyState
          title={`No rows loaded for ${stageLabel(source)}`}
          hint="Ingest the matching status workbook from Uploads."
        />
      )}

      <Panel
        className="mt-4"
        title="Stage rows"
        subtitle="Latest 100 rows from the source workbook"
      >
        {rows.isLoading ? (
          <Loading label="Loading stage rows" />
        ) : rows.error ? (
          <ErrorNote error={rows.error} />
        ) : (rows.data ?? []).length === 0 ? (
          <EmptyState title="Nothing to show yet" />
        ) : (
          <TableWrap>
            <table className="table-base">
              <thead>
                <tr>
                  <th>Order</th>
                  <th>Design</th>
                  <th>Buyer</th>
                  <th>Process</th>
                  <th className="text-right">Order qty</th>
                  <th className="text-right">Delivered</th>
                  <th className="text-right">Balance</th>
                  <th>Commitment</th>
                  <th>Status</th>
                </tr>
              </thead>
              <tbody>
                {rows.data?.map((row) => (
                  <tr key={row.id}>
                    <td>
                      {row.order_no ? (
                        <Link
                          to={`/orders/${encodeURIComponent(row.order_no)}`}
                          className="font-medium text-brand hover:text-amber-700"
                        >
                          {row.order_no}
                        </Link>
                      ) : (
                        <span className="text-slate-400">-</span>
                      )}
                    </td>
                    <td>{row.design_no || "-"}</td>
                    <td>{row.buyer || "-"}</td>
                    <td className="max-w-[160px] truncate text-xs text-slate-500">
                      {row.process_name || "-"}
                    </td>
                    <td className="text-right tabular-nums">{formatQty(row.order_qty)}</td>
                    <td className="text-right tabular-nums">{formatQty(row.delivered_qty)}</td>
                    <td className="text-right tabular-nums">{formatQty(row.balance_qty)}</td>
                    <td className="whitespace-nowrap">{formatDate(row.commitment_date)}</td>
                    <td>{row.status || "-"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </TableWrap>
        )}
      </Panel>
    </>
  );
}
