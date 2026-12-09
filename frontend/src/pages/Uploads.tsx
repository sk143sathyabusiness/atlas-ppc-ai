import { useRef, useState, type DragEvent, type FormEvent } from "react";

import { useUploadExcel, useUploads } from "../api/hooks";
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

export default function Uploads() {
  const [file, setFile] = useState<File | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const inputRef = useRef<HTMLInputElement>(null);

  const uploads = useUploads();
  const upload = useUploadExcel();
  const source = file ? detectSource(file.name) : null;

  function choose(nextFile: File | null | undefined) {
    setMessage(null);
    setFile(nextFile ?? null);
    upload.reset();
  }

  function onDrop(event: DragEvent<HTMLLabelElement>) {
    event.preventDefault();
    choose(event.dataTransfer.files?.[0]);
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    if (!file || !source) return;
    const form = new FormData();
    form.append("file", file);
    form.append("source", source);

    upload.mutate(form, {
      onSuccess: (result) => {
        const parts = result.sources?.length
          ? result.sources
              .map((part) => `${stageLabel(part.source)} ${formatQty(part.rows)}`)
              .join(", ")
          : `${stageLabel(result.source)} ${formatQty(result.rows)}`;
        setMessage(
          `${parts} rows loaded` +
            (result.skipped ? `, ${formatQty(result.skipped)} skipped` : "") +
            ".",
        );
        setFile(null);
        if (inputRef.current) inputRef.current.value = "";
      },
    });
  }

  return (
    <>
      <PageHeader
        title="Data in"
        subtitle="Drop the daily workbook. The file name tells the system which file it is."
      />

      <div className="grid gap-3 xl:grid-cols-2">
        <Panel title="Ingest workbook" subtitle=".xlsx or .xlsm · replaces that source">
          <form onSubmit={submit}>
            <label
              htmlFor="upload-file"
              className="flex cursor-pointer flex-col items-center justify-center border border-dashed border-slate-300 bg-slate-50 px-4 py-10 text-center hover:border-slate-400"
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
                className="btn-primary ml-auto"
                disabled={!file || !source || upload.isPending}
              >
                {upload.isPending ? "Ingesting..." : "Ingest workbook"}
              </button>
            </div>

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
            {upload.error ? (
              <div className="mt-2">
                <ErrorNote error={upload.error} />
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
