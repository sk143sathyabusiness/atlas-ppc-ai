import { useDeferredValue, useEffect, useMemo, useState } from "react";

import { useImportCommitments, useSaveCommitment, useWorkspace } from "../api/hooks";
import { useAuth } from "../auth/AuthContext";
import { KpiCard, PageHeader, Panel } from "../components/ui";
import { RefreshButton } from "../components/ui";
import { formatQty } from "../lib/format";
import type { WorkspaceRow } from "../lib/types";

const STATUS_TONE: Record<string, string> = {
  DELAY: "bg-rose-50 text-rose-700 border-rose-200",
  PENDING: "bg-amber-50 text-amber-700 border-amber-200",
  ONTIME: "bg-emerald-50 text-emerald-700 border-emerald-200",
  NA: "bg-slate-50 text-slate-600 border-slate-200",
};

function shortDate(value: string | null): string {
  if (!value) return "—";
  const date = new Date(`${value}T00:00:00`);
  if (Number.isNaN(date.getTime())) return value;
  return date.toLocaleDateString("en-GB", { day: "2-digit", month: "short", year: "2-digit" });
}

export default function TnaWorkspace() {
  const { actor } = useAuth();
  const [category, setCategory] = useState("");
  const [group, setGroup] = useState("");
  const [search, setSearch] = useState("");
  const deferredSearch = useDeferredValue(search);
  const [page, setPage] = useState(1);
  const [target, setTarget] = useState<WorkspaceRow | null>(null);
  const [revised, setRevised] = useState("");
  const [feedback, setFeedback] = useState("");

  const [importProcess, setImportProcess] = useState("");
  const [importFile, setImportFile] = useState<File | null>(null);
  useEffect(() => setPage(1), [category, group, deferredSearch]);

  const workspace = useWorkspace({
    category: category || undefined,
    status_group: group || undefined,
    search: deferredSearch || undefined,
    page,
    page_size: 60,
  });
  const save = useSaveCommitment();
  const importer = useImportCommitments();
  const data = workspace.data;

  const rows = data?.items ?? [];
  const counts = data?.counts ?? {};
  const byCategory = data?.by_category ?? {};

  const orderedGroups = useMemo(
    () => data?.status_groups ?? [],
    [data?.status_groups],
  );

  const openRevision = (row: WorkspaceRow) => {
    setTarget(row);
    setRevised(row.current_commitment ?? "");
    setFeedback(row.feedback ?? "");
  };

  const submitRevision = () => {
    if (!target || !revised) return;
    save.mutate(
      {
        order_no: target.order_no,
        design_no: target.design_no,
        process: target.process,
        revised_commitment: revised,
        feedback,
        updated_by_process: actor || target.process || "PPC",
      },
      { onSuccess: () => setTarget(null) },
    );
  };

  return (
    <div>
      <PageHeader
        title="TNA Workspace"
        subtitle={
          data
            ? `${data.total} process rows · same status and ageing rules as the Streamlit app · built ${data.generated_at.replace("T", " ")}`
            : "Loading process commitments…"
        }
        step="tna"
        source="process commitment sheets · saved revisions win over the workbook"
        actions={
          <>
            <input
              value={search}
              onChange={(event) => setSearch(event.target.value)}
              placeholder="Order, design, buyer, owner…"
              className="field w-56"
            />
            <RefreshButton onRefresh={() => void workspace.refetch()} />
          </>
        }
      />

      <div className="mb-3 grid grid-cols-2 gap-2 md:grid-cols-5">
        {orderedGroups.map((name) => (
          <button
            key={name}
            type="button"
            onClick={() => setGroup(group === name ? "" : name)}
            className={`text-left ${group === name ? "ring-1 ring-slate-400" : ""}`}
          >
            <KpiCard
              label={name}
              value={counts[name] ?? 0}
              tone={
                name === "Pending over due"
                  ? "bad"
                  : name === "Pending on track"
                    ? "warn"
                    : name === "Completed on time"
                      ? "good"
                      : "default"
              }
              hint={group === name ? "filtering" : undefined}
            />
          </button>
        ))}
      </div>

      <div className="mb-3 flex flex-wrap items-end gap-2 rounded-panel border border-line bg-paper px-2.5 py-2 shadow-card">
        <label className="text-[10px] uppercase tracking-[0.07em] text-slate-500">
          Process
          <input
            value={importProcess}
            onChange={(event) => setImportProcess(event.target.value)}
            placeholder={actor || "PPC"}
            className="mt-1 block w-36 border border-line px-2 py-1 text-[12px] normal-case tracking-normal text-ink"
          />
        </label>
        <label className="text-[10px] uppercase tracking-[0.07em] text-slate-500">
          Revised commitment sheet
          <input
            type="file"
            accept=".xlsx,.xlsm"
            onChange={(event) => setImportFile(event.target.files?.[0] ?? null)}
            className="mt-1 block w-64 text-[11px] normal-case tracking-normal text-slate-600"
          />
        </label>
        <button
          type="button"
          disabled={!importFile || importer.isPending}
          onClick={() => {
            if (!importFile) return;
            const form = new FormData();
            form.set("file", importFile);
            form.set("process", importProcess || actor || "PPC");
            importer.mutate(form, { onSuccess: () => setImportFile(null) });
          }}
          className="btn-primary px-3 py-1.5 text-[11px]"
        >
          {importer.isPending ? "Importing…" : "Import revisions"}
        </button>
        <span className="text-[11px] text-slate-500">
          {importer.isSuccess
            ? `${importer.data.imported} rows saved for ${importer.data.process} (${importer.data.skipped} skipped).`
            : importer.isError
              ? (importer.error as Error).message
              : "Order No + Revised Commitment columns · saved overrides win"}
        </span>
      </div>

      <div className="mb-3 flex flex-wrap gap-1.5">
        <button
          type="button"
          onClick={() => setCategory("")}
          className={`rounded-lg border px-2 py-1 text-[11px] transition-colors duration-200 ${
            category === ""
              ? "border-sea-600 bg-accent text-white"
              : "border-line bg-paper text-slate-600 hover:border-[#a7d8cf] hover:text-ink"
          }`}
        >
          All categories
        </button>
        {(data?.categories ?? []).map((name) => {
          const countsFor = byCategory[name];
          return (
            <button
              key={name}
              type="button"
              onClick={() => setCategory(category === name ? "" : name)}
              className={`rounded-lg border px-2 py-1 text-[11px] transition-colors duration-200 ${
                category === name
                  ? "border-sea-600 bg-accent text-white"
                  : "border-line bg-paper text-slate-600 hover:border-[#a7d8cf] hover:text-ink"
              }`}
            >
              {name}
              <span className="ml-1.5 font-mono text-[10px] opacity-70">{countsFor?.total ?? 0}</span>
              {countsFor?.overdue ? (
                <span className="ml-1 bg-rose-600 px-1 font-mono text-[9px] text-white">
                  {countsFor.overdue}
                </span>
              ) : null}
            </button>
          );
        })}
      </div>

      <Panel flush>
        <div className="max-h-[62vh] overflow-auto">
          <table className="table-base">
            <thead className="text-left">
              <tr className="border-b border-line text-[10px] uppercase tracking-[0.07em] text-slate-500">
                <th className="px-2.5 py-2 font-semibold">Order</th>
                <th className="px-2.5 py-2 font-semibold">Design</th>
                <th className="px-2.5 py-2 font-semibold">Buyer</th>
                <th className="px-2.5 py-2 font-semibold">Process</th>
                <th className="px-2.5 py-2 font-semibold">Owner</th>
                <th className="px-2.5 py-2 font-semibold">Commitment</th>
                <th className="px-2.5 py-2 font-semibold">Completed</th>
                <th className="px-2.5 py-2 font-semibold">Status</th>
                <th className="px-2.5 py-2 text-right font-semibold">Ageing</th>
                <th className="px-2.5 py-2" />
              </tr>
            </thead>
            <tbody>
              {rows.map((row) => (
                <tr key={row.entity_key} className="border-b border-line/70 hover:bg-slate-50">
                  <td className="px-2.5 py-1.5 font-mono text-[11px]">{row.order_no}</td>
                  <td className="px-2.5 py-1.5">{row.design_no}</td>
                  <td className="px-2.5 py-1.5 text-slate-600">{row.buyer || "—"}</td>
                  <td className="px-2.5 py-1.5">{row.process}</td>
                  <td className="px-2.5 py-1.5 text-slate-600">{row.owner || "—"}</td>
                  <td className="px-2.5 py-1.5 font-mono text-[11px]">
                    {shortDate(row.current_commitment)}
                    {row.commitment_date && row.current_commitment !== row.commitment_date ? (
                      <span className="ml-1 text-[9px] uppercase text-amber-700">rev</span>
                    ) : null}
                  </td>
                  <td className="px-2.5 py-1.5 font-mono text-[11px] text-slate-600">
                    {shortDate(row.completed_date)}
                  </td>
                  <td className="px-2.5 py-1.5">
                    <span
                      className={`border px-1.5 py-0.5 text-[10px] ${STATUS_TONE[row.status_type] ?? STATUS_TONE.NA}`}
                      title={row.status_group}
                    >
                      {row.status}
                    </span>
                  </td>
                  <td
                    className={`px-2.5 py-1.5 text-right font-mono tabular-nums ${
                      row.ageing_days > 0 ? "text-rose-700" : "text-slate-500"
                    }`}
                  >
                    {row.ageing_days}
                  </td>
                  <td className="px-2.5 py-1.5 text-right">
                    <button
                      type="button"
                      onClick={() => openRevision(row)}
                      className="border border-line px-1.5 py-0.5 text-[10px] text-slate-600 hover:border-slate-400"
                    >
                      Revise
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          {!rows.length ? (
            <p className="px-3 py-10 text-center text-[12px] text-slate-500">
              {workspace.isLoading
                ? "Building the workspace…"
                : "No TNA rows for this filter. Load a workbook under Data in."}
            </p>
          ) : null}
        </div>
        {rows.length && (data?.pages ?? 1) > 1 ? (
          <div className="flex items-center justify-between border-t border-line px-3 py-2">
            <span className="text-[11px] text-slate-500">
              {formatQty(data?.total ?? 0)} rows · page {data?.page} / {data?.pages}
            </span>
            <div className="flex gap-2">
              <button
                type="button"
                className="btn-ghost px-2 py-1 text-[11px]"
                disabled={page <= 1}
                onClick={() => setPage((current) => Math.max(1, current - 1))}
              >
                Previous
              </button>
              <button
                type="button"
                className="btn-ghost px-2 py-1 text-[11px]"
                disabled={page >= (data?.pages ?? 1)}
                onClick={() => setPage((current) => current + 1)}
              >
                Next
              </button>
            </div>
          </div>
        ) : null}
      </Panel>

      {target ? (
        <div className="fixed inset-0 z-40 grid place-items-center bg-slate-900/40 p-4">
          <div className="w-full max-w-md overflow-hidden rounded-panel border border-line bg-paper shadow-drawer">
            <div className="border-b border-line px-4 py-2.5">
              <p className="text-[11px] font-semibold uppercase tracking-[0.08em] text-slate-700">
                Revise commitment
              </p>
              <p className="text-[11px] text-slate-500">
                {target.order_no} · {target.design_no} · {target.process}
              </p>
            </div>
            <div className="space-y-3 p-4">
              <label className="block text-[11px] text-slate-600">
                New commitment date
                <input
                  type="date"
                  value={revised}
                  onChange={(event) => setRevised(event.target.value)}
                  className="mt-1 w-full border border-line px-2 py-1.5 text-[12px]"
                />
              </label>
              <label className="block text-[11px] text-slate-600">
                Feedback
                <textarea
                  value={feedback}
                  onChange={(event) => setFeedback(event.target.value)}
                  rows={3}
                  className="mt-1 w-full border border-line px-2 py-1.5 text-[12px]"
                />
              </label>
              <p className="text-[11px] text-slate-500">
                Acting as <span className="font-semibold">{actor || target.process || "PPC"}</span>. Saved
                revisions win over the workbook dates and are written to TNA history.
              </p>
              {save.isError ? (
                <p className="text-[11px] text-rose-700">{(save.error as Error).message}</p>
              ) : null}
            </div>
            <div className="flex justify-end gap-2 border-t border-line px-4 py-2.5">
              <button
                type="button"
                onClick={() => setTarget(null)}
                className="btn-secondary"
              >
                Cancel
              </button>
              <button
                type="button"
                disabled={!revised || save.isPending}
                onClick={submitRevision}
                className="btn-primary"
              >
                {save.isPending ? "Saving…" : "Save revision"}
              </button>
            </div>
          </div>
        </div>
      ) : null}
    </div>
  );
}
