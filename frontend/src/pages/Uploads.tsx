import { useRef, useState, type DragEvent, type FormEvent } from "react";

import { useRole } from "../auth/RoleContext";
import { api } from "../api/client";
import { useUploads } from "../api/hooks";
import {
  EmptyState,
  ErrorNote,
  Loading,
  PageHeader,
  Panel,
  Pill,
} from "../components/ui";
import { formatDateTime, formatQty, stageLabel } from "../lib/format";
import { detectSource } from "../lib/source";

const BATCH_ROWS = 500;

type SheetPayload = {
  source: string;
  header: string[];
  rows: unknown[][];
};

function sourceForSheet(name: string): string | null {
  const text = name.toLowerCase();
  if (text.includes("yarn dye")) return "YD";
  if (text.includes("wvg") || text.includes("weav")) return "YD_WVG";
  if (text.includes("yarn")) return "YARN";
  if (text.includes("greige") || text.includes("grey")) return "GREIGE";
  if (text.includes("fdfp") || text.includes("printing")) return "FDFP";
  if (text.includes("overall") || text.includes("meeting") || text.includes("master")) {
    return "master";
  }
  return null;
}

async function readSheets(file: File, fallback: string): Promise<SheetPayload[]> {
  const XLSX = await import("xlsx");
  const workbook = XLSX.read(await file.arrayBuffer(), { type: "array" });
  const payloads: SheetPayload[] = [];
  workbook.SheetNames.forEach((name) => {
    const source = sourceForSheet(name) ?? (workbook.SheetNames.length === 1 ? fallback : null);
    if (!source) return;
    const cells = XLSX.utils.sheet_to_json<unknown[]>(workbook.Sheets[name], {
      header: 1,
      raw: true,
      defval: null,
      blankrows: false,
    });
    const headerIndex = cells.findIndex(
      (row) => row.filter((cell) => cell !== null && cell !== "").length >= 3,
    );
    if (headerIndex < 0) return;
    payloads.push({
      source,
      header: cells[headerIndex].map((cell) => String(cell ?? "")),
      rows: cells.slice(headerIndex + 1),
    });
  });
  return payloads;
}

export default function Uploads() {
  const [file, setFile] = useState<File | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [progress, setProgress] = useState<{ label: string; percent: number } | null>(null);
  const inputRef = useRef<HTMLInputElement>(null);

  const uploads = useUploads();
  const { writable, role } = useRole();
  const source = file ? detectSource(file.name) : null;
  const busy = progress !== null;

  function choose(nextFile: File | null | undefined) {
    setMessage(null);
    setError(null);
    setFile(nextFile ?? null);
  }

  function onDrop(event: DragEvent<HTMLLabelElement>) {
    event.preventDefault();
    choose(event.dataTransfer.files?.[0]);
  }

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (!file || !source || busy) return;
    setMessage(null);
    setError(null);
    try {
      const payloads = await readSheets(file, source);
      if (!payloads.length) {
        throw new Error("No recognisable sheets were found in this workbook.");
      }
      const total = payloads.reduce((sum, sheet) => sum + sheet.rows.length, 0);
      let sent = 0;
      let rowsLoaded = 0;
      let skipped = 0;
      for (const sheet of payloads) {
        const begin = await api.uploadBegin({
          file_name: file.name,
          source: sheet.source,
          replace: true,
        });
        let batchRows = 0;
        let batchSkipped = 0;
        try {
          for (let offset = 0; offset < sheet.rows.length; offset += BATCH_ROWS) {
            const result = await api.uploadBatch({
              upload_id: begin.id,
              header: sheet.header,
              rows: sheet.rows.slice(offset, offset + BATCH_ROWS),
              offset,
            });
            batchRows += result.rows;
            batchSkipped += result.skipped;
            sent += Math.min(BATCH_ROWS, sheet.rows.length - offset);
            setProgress({
              label: `${stageLabel(sheet.source)} · ${formatQty(sent)} / ${formatQty(total)}`,
              percent: total ? Math.round((sent / total) * 100) : 100,
            });
          }
          await api.uploadFinish({
            upload_id: begin.id,
            rows: batchRows,
            skipped: batchSkipped,
          });
          rowsLoaded += batchRows;
          skipped += batchSkipped;
        } catch (cause) {
          await api.uploadFinish({
            upload_id: begin.id,
            rows: batchRows,
            skipped: batchSkipped,
            failed: true,
            error: String(cause),
          });
          throw cause;
        }
      }
      setMessage(
        `${formatQty(rowsLoaded)} rows loaded` +
          (skipped ? `, ${formatQty(skipped)} skipped` : "") +
          ".",
      );
      setFile(null);
      if (inputRef.current) inputRef.current.value = "";
      void uploads.refetch();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : String(cause));
    } finally {
      setProgress(null);
    }
  }

  return (
    <>
      <PageHeader
        title="Data in"
        subtitle="Drop the daily workbook. It is parsed in your browser and uploaded in safe batches."
      />

      <div className="grid gap-3 xl:grid-cols-2">
        <Panel title="Ingest workbook" subtitle=".xlsx or .xlsm · replaces each detected source">
          <form onSubmit={submit}>
            <label
              htmlFor="upload-file"
              className="flex cursor-pointer flex-col items-center justify-center border border-dashed border-slate-300 bg-slate-50 px-4 py-10 text-center transition-[border-color,background-color] duration-300 [transition-timing-function:cubic-bezier(0.22,1,0.36,1)] hover:border-sky-400 hover:bg-sky-50/40"
              onDragOver={(event) => event.preventDefault()}
              onDrop={onDrop}
            >
              <span className="font-mono text-[11px] uppercase tracking-[0.1em] text-slate-500">
                {file ? file.name : "Drop workbook or click to choose"}
              </span>
              <span className="mt-2 text-[11px] text-slate-500">
                Include Yarn, YD, WVG, Greige, FDFP or Meeting in the file name
              </span>
              <input
                id="upload-file"
                ref={inputRef}
                type="file"
                accept=".xlsx,.xlsm"
                className="sr-only"
                onChange={(event) => choose(event.target.files?.[0])}
              />
            </label>

            <div className="mt-3 flex flex-wrap items-center gap-2 border border-line px-3 py-2">
              <span className="kicker">Detected source</span>
              {file ? (
                source ? (
                  <Pill tone="good">{stageLabel(source)}</Pill>
                ) : (
                  <Pill tone="bad">Not recognised</Pill>
                )
              ) : (
                <span className="text-xs text-slate-400">waiting for a file</span>
              )}
              <button
                type="submit"
                className="btn-primary ml-auto disabled:opacity-50"
                disabled={!file || !source || busy || !writable}
              >
                {busy ? "Uploading..." : writable ? "Upload workbook" : "View only"}
              </button>
            </div>

            {progress ? (
              <div className="mt-3" role="status" aria-live="polite">
                <div className="flex justify-between text-[11px] text-slate-600">
                  <span>{progress.label}</span>
                  <span className="num">{progress.percent}%</span>
                </div>
                <div className="mt-1 h-1.5 w-full bg-slate-100">
                  <div
                    className="h-full bg-sky-600 transition-[width] duration-300 [transition-timing-function:cubic-bezier(0.16,1,0.3,1)]"
                    style={{ width: `${progress.percent}%` }}
                  />
                </div>
              </div>
            ) : null}

            {!writable ? (
              <p className="mt-2 border border-line bg-slate-50 px-3 py-2 text-[11px] text-slate-600">
                The {role} role can review uploads but cannot ingest data. Switch to
                Merchandiser or Coordinator to upload.
              </p>
            ) : null}
            {file && !source ? (
              <p className="mt-2 text-[11px] text-rose-600">
                Rename the file so it contains Yarn, YD, WVG, Greige, FDFP or Meeting.
              </p>
            ) : null}
            {message ? (
              <p className="mt-2 border border-emerald-200 bg-emerald-50 px-3 py-2 text-xs text-emerald-700">
                {message}
              </p>
            ) : null}
            {error ? (
              <div className="mt-2">
                <ErrorNote error={error} />
              </div>
            ) : null}
          </form>
        </Panel>

        <Panel flush title="Recent uploads" subtitle="Last 50 batches">
          {uploads.isLoading ? (
            <div className="px-3">
              <Loading label="Loading uploads" />
            </div>
          ) : uploads.error ? (
            <div className="p-3">
              <ErrorNote error={uploads.error} />
            </div>
          ) : (uploads.data ?? []).length === 0 ? (
            <div className="p-3">
              <EmptyState
                title="No uploads yet"
                hint="Drop the first workbook, or run backend/scripts/ingest_excel.py."
              />
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="table-base">
                <thead>
                  <tr>
                    <th>File</th>
                    <th>Source</th>
                    <th className="text-right">Rows</th>
                    <th>Status</th>
                    <th>When</th>
                  </tr>
                </thead>
                <tbody>
                  {uploads.data?.map((batch) => (
                    <tr key={batch.id}>
                      <td className="max-w-[220px] truncate font-medium">{batch.file_name}</td>
                      <td className="whitespace-nowrap text-[11px]">
                        {stageLabel(batch.source)}
                      </td>
                      <td className="num text-right">
                        {formatQty(
                          Object.values(batch.row_counts ?? {}).reduce<number>(
                            (total, value) => total + Number(value || 0),
                            0,
                          ),
                        )}
                      </td>
                      <td>
                        <Pill
                          tone={
                            batch.status === "completed"
                              ? "good"
                              : batch.status === "failed"
                                ? "bad"
                                : "warn"
                          }
                        >
                          {batch.status}
                        </Pill>
                        {batch.error ? (
                          <p className="mt-0.5 max-w-[200px] truncate text-[10px] text-rose-600">
                            {batch.error}
                          </p>
                        ) : null}
                      </td>
                      <td className="whitespace-nowrap text-[11px] text-slate-500">
                        {formatDateTime(batch.created_at)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Panel>
      </div>
    </>
  );
}
