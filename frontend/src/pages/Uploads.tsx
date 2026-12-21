import { useEffect, useRef, useState, type DragEvent, type FormEvent } from "react";

import { ROLE_LABELS, useRole } from "../auth/RoleContext";
import { api } from "../api/client";
import { useUploads } from "../api/hooks";
import {
  EmptyState,
  ErrorNote,
  Loading,
  PageHeader,
  Panel,
  Pill,
  RefreshButton,
} from "../components/ui";
import { formatDateTime, formatQty, stageLabel } from "../lib/format";
import {
  ProgressMeter,
  formatBytes,
  formatElapsed,
  formatEta,
} from "../lib/progress";
import type { UploadPreview } from "../lib/types";
import { detectSource } from "../lib/source";
import { CloudFilePicker } from "../components/CloudFilePicker";
import type { CloudFile, CloudProvider } from "../lib/cloud";

const BATCH_ROWS = 500;
/** Pasted free-tier workflow guard: keep workbooks under the 50 MB
 * Supabase Storage single-file cap (and the backend's matching limit). */
const MAX_UPLOAD_BYTES = 45 * 1024 * 1024;

function uploadSizeError(file: File): string | null {
  if (file.size <= MAX_UPLOAD_BYTES) return null;
  const mb = (file.size / 1024 / 1024).toFixed(1);
  return `Workbook is ${mb} MB; uploads are capped at 45 MB. Save it as .xlsb or split it, then try again.`;
}

type UploadStatus = {
  label: string;
  /** null renders an indeterminate bar (e.g. while the browser parses the file). */
  percent: number | null;
  detail: string | null;
  eta: string | null;
};

type SheetPayload = {
  source: string;
  replace: boolean;
  header: string[];
  rows: unknown[][];
};

function sourceForSheet(name: string): { source: string; primary: boolean } | null {
  const text = name.trim().toLowerCase();
  // Dashboard sheets ("Dash YD", "Dash Wvg") are summary pivots, not data.
  if (text.startsWith("dash")) return null;
  if (text === "yd-fdfp" || text === "washing" || text === "gada" || text === "ocr") {
    return { source: "FDFP", primary: false };
  }
  if (text === "short" || text === "shortage" || text === "tough") {
    return { source: "YD_WVG", primary: false };
  }
  if (text.includes("yarn dye") || text === "yd") return { source: "YD", primary: true };
  if (text.includes("wvg") || text.includes("weav")) return { source: "YD_WVG", primary: true };
  if (text.includes("yarn")) return { source: "YARN", primary: true };
  if (text.includes("greige") || text.includes("grey")) return { source: "GREIGE", primary: true };
  if (text.includes("fdfp") || text.includes("printing")) return { source: "FDFP", primary: true };
  if (text.includes("overall") || text.includes("meeting") || text.includes("master")) {
    return { source: "master", primary: true };
  }
  return null;
}

const FACTORY_PLAN_HEADER = [
  "unit",
  "line",
  "plan_date",
  "yd_status",
  "fdfp_status",
  "trims_status",
  "buyer",
  "order_no",
  "design_no",
  "product",
  "size",
  "colour",
  "qty",
  "sam",
  "operators",
  "prod_per_operator",
  "target_qty",
  "remarks",
];

function cellText(value: unknown): string {
  if (value === null || value === undefined) return "";
  return String(value).trim();
}

function readFactoryPlanSheets(
  XLSX: typeof import("xlsx"),
  workbook: import("xlsx").WorkBook,
): SheetPayload[] {
  const outRows: unknown[][] = [];

  for (const sheetName of workbook.SheetNames) {
    if (/^sheet\d/i.test(sheetName.trim())) continue;
    const cells = XLSX.utils.sheet_to_json<unknown[]>(workbook.Sheets[sheetName], {
      header: 1,
      raw: true,
      defval: null,
      blankrows: false,
    });
    if (cells.length < 2) continue;

    // Find the header row containing BUYER / ORDER columns (rows 0..4)
    let headerIdx = -1;
    let buyerCols: number[] = [];
    for (let r = 0; r < Math.min(6, cells.length); r += 1) {
      const row = cells[r] ?? [];
      const found: number[] = [];
      row.forEach((cell, c) => {
        const t = cellText(cell).toUpperCase();
        if (t === "BUYER" || t === "BUYER NO" || t.endsWith("-BUYER") || t.endsWith("BUYER")) {
          found.push(c);
        }
      });
      if (found.length > 0) {
        headerIdx = r;
        buyerCols = found;
        break;
      }
    }
    if (headerIdx < 0) continue;

    const headerRow = cells[headerIdx] ?? [];
    const lineBannerRow = headerIdx > 0 ? cells[headerIdx - 1] ?? [] : [];

    // Check if this is a flat table (e.g. OSF PLAN) vs multi-line side-by-side blocks
    if (buyerCols.length === 1 && headerRow.some((c) => cellText(c).toUpperCase() === "ORDER NO")) {
      const idxMap: Record<string, number> = {};
      headerRow.forEach((c, idx) => {
        idxMap[cellText(c).toUpperCase()] = idx;
      });
      for (let r = headerIdx + 1; r < cells.length; r += 1) {
        const row = cells[r] ?? [];
        const buyer = cellText(row[idxMap["BUYER NO"] ?? idxMap["BUYER"] ?? -1]);
        const orderNo = cellText(row[idxMap["ORDER NO"] ?? -1]);
        if (!buyer && !orderNo) continue;
        outRows.push([
          sheetName.trim(),
          cellText(row[idxMap["FILLING LOCATION"] ?? -1]) || "MAIN",
          row[idxMap["SHIPMENT"] ?? -1] ?? null,
          "",
          "",
          "",
          buyer,
          orderNo,
          cellText(row[idxMap["DESIGN NO"] ?? -1]),
          cellText(row[idxMap["PRODUCT"] ?? -1]) || cellText(row[idxMap["DESIGN NAME"] ?? -1]),
          cellText(row[idxMap["SIZE"] ?? -1]),
          cellText(row[idxMap["COLOUR"] ?? -1]),
          row[idxMap["PO QTY"] ?? -1] ?? 0,
          0,
          0,
          0,
          0,
          cellText(row[idxMap["FILLING PROCESS"] ?? -1]),
        ]);
      }
      continue;
    }

    // Multi-line side-by-side unit sheets (HO, AT, KP UNIT, A3, A4, A5, C3, C28, etc.)
    const blocks = buyerCols.map((bCol, i) => {
      const nextBCol = buyerCols[i + 1] ?? headerRow.length + 12;
      const start = Math.max(0, bCol - 4);
      const end = Math.min(headerRow.length, nextBCol - 4);
      let lineName = "";
      for (let c = start; c < Math.min(end, lineBannerRow.length); c += 1) {
        const val = cellText(lineBannerRow[c]);
        if (val) {
          lineName = val;
          break;
        }
      }
      if (!lineName) lineName = `LINE ${i + 1}`;

      const findCol = (patterns: string[]): number => {
        for (let c = start; c < end; c += 1) {
          const h = cellText(headerRow[c]).toUpperCase();
          if (patterns.some((p) => h === p || h.endsWith(`-${p}`) || h.endsWith(` ${p}`) || h.includes(p))) {
            return c;
          }
        }
        return -1;
      };

      return {
        lineName,
        dateCol: findCol(["DATE"]) >= 0 ? findCol(["DATE"]) : 0,
        ydCol: findCol(["YD"]),
        fdfpCol: findCol(["FDFP"]),
        trimsCol: findCol(["TRIMS"]),
        buyerCol: bCol,
        orderCol: findCol(["ORDER"]),
        productCol: findCol(["PRODUCT"]),
        qtyCol: findCol(["QTY"]),
        designCol: findCol(["DESIGN NAME", "DESIGN NO", "DESIGN"]),
        samCol: findCol(["SAM"]),
        opsCol: findCol(["OPRTS", "NO OF MC", "MP"]),
        prodOpCol: findCol(["PRODUCT/OPERATOR", "PROD/OPRTOR"]),
        targetCol: findCol(["TARGET"]),
        colourCol: findCol(["COLOUR", "COLOR"]),
        remarksCol: findCol(["REMARKS"]),
      };
    });

    for (let r = headerIdx + 1; r < cells.length; r += 1) {
      const row = cells[r] ?? [];
      for (const blk of blocks) {
        const buyer = cellText(row[blk.buyerCol]);
        const orderNo = blk.orderCol >= 0 ? cellText(row[blk.orderCol]) : "";
        const product = blk.productCol >= 0 ? cellText(row[blk.productCol]) : "";
        if (!buyer && !orderNo && !product) continue;
        outRows.push([
          sheetName.trim(),
          blk.lineName,
          row[blk.dateCol] ?? row[0] ?? null,
          blk.ydCol >= 0 ? cellText(row[blk.ydCol]) : "",
          blk.fdfpCol >= 0 ? cellText(row[blk.fdfpCol]) : "",
          blk.trimsCol >= 0 ? cellText(row[blk.trimsCol]) : "",
          buyer,
          orderNo,
          blk.designCol >= 0 ? cellText(row[blk.designCol]) : "",
          product,
          "",
          blk.colourCol >= 0 ? cellText(row[blk.colourCol]) : "",
          blk.qtyCol >= 0 ? row[blk.qtyCol] ?? 0 : 0,
          blk.samCol >= 0 ? row[blk.samCol] ?? 0 : 0,
          blk.opsCol >= 0 ? row[blk.opsCol] ?? 0 : 0,
          blk.prodOpCol >= 0 ? row[blk.prodOpCol] ?? 0 : 0,
          blk.targetCol >= 0 ? row[blk.targetCol] ?? 0 : 0,
          blk.remarksCol >= 0 ? cellText(row[blk.remarksCol]) : "",
        ]);
      }
    }
  }

  if (!outRows.length) return [];
  return [
    {
      source: "FACTORY_PLAN",
      replace: true,
      header: FACTORY_PLAN_HEADER,
      rows: outRows,
    },
  ];
}

async function readSheets(file: File, fallback: string): Promise<SheetPayload[]> {
  const XLSX = await import("xlsx");
  const workbook = XLSX.read(await file.arrayBuffer(), { type: "array" });
  if (fallback === "FACTORY_PLAN") {
    return readFactoryPlanSheets(XLSX, workbook);
  }
  const payloads: SheetPayload[] = [];
  const seenSources = new Set<string>();
  // Sheet names drift between daily files. When no sheet name matches but
  // the file name detected a source, remember the first sheet carrying a
  // real order/design header and use it as that source (mirrors the
  // server-side fallback in ingest_workbook / _detect_master_sheet).
  const fallbackHolder: {
    current: { name: string; cells: unknown[][]; headerIndex: number } | null;
  } = { current: null };
  workbook.SheetNames.forEach((name) => {
    const matched = sourceForSheet(name);
    const source = matched?.source ?? (workbook.SheetNames.length === 1 ? fallback : null);
    const cells = XLSX.utils.sheet_to_json<unknown[]>(workbook.Sheets[name], {
      header: 1,
      raw: true,
      defval: null,
      blankrows: false,
    });
    // Mirror the server's header detection: the real header carries an
    // order/design column plus a qty or buyer column. A banner/title row
    // with >=3 cells is not a header and made batch uploads crash.
    const norm = (value: unknown) =>
      String(value ?? "").toLowerCase().replace(/[^a-z0-9]/g, "");
    const orderKeys = ["orderno", "ordernumber", "pono", "po", "designno", "design", "cardno", "designnumber"];
    const measureKeys = ["poqty", "orderqty", "deliveredqty", "delivered", "qty", "totalqty", "quantity"];
    const buyerKeys = ["buyer", "buyername", "customer", "customername"];
    const strictIndex = cells.findIndex((row) => {
      const keys = new Set(row.map(norm).filter(Boolean));
      return (
        orderKeys.some((key) => keys.has(key)) &&
        (measureKeys.some((key) => keys.has(key)) || buyerKeys.some((key) => keys.has(key)))
      );
    });
    // A sheet whose name matches a stage but has no order/design header is
    // not a stage table (for example a summary pivot). Sending its title row
    // as the header made the batch endpoint reject the whole upload.
    if (strictIndex < 0) return;
    const headerIndex = strictIndex;
    if (!source) {
      if (fallbackHolder.current === null && strictIndex >= 0) {
        fallbackHolder.current = { name, cells, headerIndex: strictIndex };
      }
      return;
    }
    const shouldReplace = !seenSources.has(source) && (matched?.primary ?? true);
    seenSources.add(source);
    const header = [...cells[headerIndex].map((cell) => String(cell ?? "")), "_sheet"];
    const rows = cells.slice(headerIndex + 1).map((row) => [...row, name.trim()]);
    payloads.push({
      source,
      replace: shouldReplace,
      header,
      rows,
    });
  });
  if (!payloads.length && fallbackHolder.current) {
    const { name, cells, headerIndex } = fallbackHolder.current;
    payloads.push({
      source: fallback,
      replace: true,
      header: [...cells[headerIndex].map((cell) => String(cell ?? "")), "_sheet"],
      rows: cells.slice(headerIndex + 1).map((row) => [...row, name.trim()]),
    });
  }
  // Ensure primary sheets run before secondary sheets for each source
  payloads.sort((a, b) => Number(b.replace) - Number(a.replace));
  return payloads;
}

export default function Uploads() {
  const [file, setFile] = useState<File | null>(null);
  const [mode, setMode] = useState<"browser" | "server">("browser");
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [progress, setProgress] = useState<UploadStatus | null>(null);
  const [preview, setPreview] = useState<UploadPreview | null>(null);
  const [showCloudPicker, setShowCloudPicker] = useState(false);
  const inputRef = useRef<HTMLInputElement>(null);
  const uploads = useUploads();
  const { writable, role } = useRole();
  const source = file ? detectSource(file.name) : null;
  const busy = progress !== null;

  async function handleCloudFileSelected(provider: CloudProvider, cloudFile: CloudFile) {
    setShowCloudPicker(false);
    setError(null);
    setMessage(null);
    setProgress({
      label: `Downloading ${cloudFile.name} from ${provider}…`,
      percent: null,
      detail: "Preparing ingestion",
      eta: "estimating…",
    });
    try {
      const result = await api.ingestCloudFile(provider, cloudFile.id, cloudFile.name);
      setMessage(
        `${formatQty(result.rows)} rows loaded` +
          (result.skipped ? `, ${formatQty(result.skipped)} skipped` : "") +
          `.`,
      );
      setFile(null);
      setPreview(null);
      if (inputRef.current) inputRef.current.value = "";
      void uploads.refetch();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : String(cause));
    } finally {
      setProgress(null);
    }
  }

  useEffect(() => {
    setPreview(null);
    if (mode !== "server" || !file || !source) return;
    let cancelled = false;
    const form = new FormData();
    form.append("file", file);
    form.append("source", source);
    api
      .uploadPreview(form)
      .then((result) => {
        if (!cancelled) setPreview(result);
      })
      .catch((cause: unknown) => {
        if (!cancelled) setError(cause instanceof Error ? cause.message : String(cause));
      });
    return () => {
      cancelled = true;
    };
  }, [file, mode, source]);

  function choose(nextFile: File | null | undefined) {
    setMessage(null);
    setError(null);
    setPreview(null);
    if (nextFile) {
      const sizeError = uploadSizeError(nextFile);
      if (sizeError) {
        setError(sizeError);
        setFile(null);
        if (inputRef.current) inputRef.current.value = "";
        return;
      }
    }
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
      if (mode === "server") {
        const meter = new ProgressMeter(file.size);
        setProgress({
          label: "Uploading workbook",
          percent: 0,
          detail: `${formatBytes(file.size)} to send`,
          eta: "estimating…",
        });
        const form = new FormData();
        form.append("file", file);
        form.append("source", source);
        form.append("replace", "true");
        const result = await api.uploadExcel(form, ({ loaded, total }) => {
          const estimate = meter.update(loaded, total);
          setProgress({
            label: "Uploading workbook",
            percent: estimate.percent,
            detail:
              `${formatBytes(loaded)} of ${formatBytes(total || file.size)}` +
              (estimate.speed ? ` · ${formatBytes(estimate.speed)}/s` : ""),
            eta: formatEta(estimate.etaMs) ?? "estimating…",
          });
        });
        setProgress({
          label: "Parsing workbook on the server",
          percent: 100,
          detail: `${formatBytes(file.size)} sent in ${formatElapsed(meter.elapsedMs)}`,
          eta: "waiting for the server",
        });
        const parts = result.sources ?? [{ source, rows: result.rows }];
        setMessage(
          `${formatQty(result.rows)} rows loaded` +
            (result.skipped ? `, ${formatQty(result.skipped)} skipped` : "") +
            parts.map((part) => ` ${stageLabel(part.source)} ${formatQty(part.rows)}`).join(" ·") +
            ".",
        );
        setFile(null);
        setPreview(null);
        if (inputRef.current) inputRef.current.value = "";
        void uploads.refetch();
        return;
      }
      setProgress({
        label: "Reading workbook in the browser",
        percent: null,
        detail: `${file.name} · ${formatBytes(file.size)}`,
        eta: "estimating…",
      });
      const payloads = await readSheets(file, source);
      if (!payloads.length) {
        throw new Error(
          "No recognisable sheets were found in this workbook. Rename a sheet to include yarn, yd, greige, fdfp, overall or master — or switch to Server upload mode.",
        );
      }
      const total = payloads.reduce((sum, sheet) => sum + sheet.rows.length, 0);
      const meter = new ProgressMeter(total);
      setProgress({
        label: "Preparing batches",
        percent: 0,
        detail: `${formatQty(total)} rows across ${payloads.length} sheet${payloads.length === 1 ? "" : "s"}`,
        eta: "estimating…",
      });
      let sent = 0;
      let rowsLoaded = 0;
      let skipped = 0;
      let unconfirmed = 0;
      for (const sheet of payloads) {
        const begin = await api.uploadBegin({
          file_name: file.name,
          source: sheet.source,
          replace: sheet.replace,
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
            const estimate = meter.update(sent);
            setProgress({
              label: `${stageLabel(sheet.source)} · ${formatQty(sent)} / ${formatQty(total)} rows`,
              percent: estimate.percent,
              detail:
                (estimate.speed ? `${formatQty(estimate.speed)} rows/s · ` : "") +
                `${formatQty(Math.max(0, total - sent))} rows to go`,
              eta: formatEta(estimate.etaMs) ?? "estimating…",
            });
          }
        } catch (cause) {
          // A chunk failed: tell the server this batch failed (best effort —
          // if even that can't get through, the stale-processing pruner
          // closes the batch later). Never mask the original error.
          try {
            await api.uploadFinish({
              upload_id: begin.id,
              rows: batchRows,
              skipped: batchSkipped,
              failed: true,
              error: String(cause),
            });
          } catch {
            /* best effort only */
          }
          throw cause;
        }
        // Every chunk is in. A lost finish response must not reclassify a
        // completed upload as failed (that is how a fully loaded master
        // plan once showed as "failed"): the finish call itself already
        // retries transient errors, and if it still cannot get through we
        // warn instead of failing — the rows are loaded either way.
        try {
          await api.uploadFinish({
            upload_id: begin.id,
            rows: batchRows,
            skipped: batchSkipped,
          });
        } catch {
          unconfirmed += 1;
        }
        rowsLoaded += batchRows;
        skipped += batchSkipped;
      }
      setMessage(
        `${formatQty(rowsLoaded)} rows loaded` +
          (skipped ? `, ${formatQty(skipped)} skipped` : "") +
          (unconfirmed
            ? `. Warning: ${unconfirmed} sheet${unconfirmed === 1 ? "" : "s"} loaded but the confirmation call dropped — check Recent uploads on the right before re-uploading.`
            : "") +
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
        subtitle={
          mode === "server"
            ? "Drop the workbook. The Render backend parses it and shows a sample before ingest."
            : "Drop the daily workbook. It is parsed in your browser and uploaded in safe batches."
        }
        step="data"
        source="your workbook files · every ingest is listed below with row counts"
        actions={<RefreshButton onRefresh={() => void uploads.refetch()} />}
      />

      {showCloudPicker ? (
        <div className="mb-3">
          <CloudFilePicker
            onClose={() => setShowCloudPicker(false)}
            onFileSelected={handleCloudFileSelected}
          />
        </div>
      ) : null}

      <div className="grid gap-3 xl:grid-cols-2">
        <Panel title="Ingest workbook" subtitle=".xlsx, .xlsm or .xlsb · replaces each detected source">
          <form onSubmit={submit}>
            <div className="mb-3 flex flex-wrap items-center gap-2">
              <span className="kicker">Parse mode</span>
              <button
                type="button"
                onClick={() => setMode("browser")}
                className={`border px-2 py-1 text-[11px] font-semibold transition-colors duration-200 ease-micro ${
                  mode === "browser"
                    ? "border-sky-500 bg-sky-50 text-sky-700"
                    : "border-line text-slate-500 hover:border-slate-400"
                }`}
              >
                Browser batches
              </button>
              <button
                type="button"
                onClick={() => setMode("server")}
                className={`border px-2 py-1 text-[11px] font-semibold transition-colors duration-200 ease-micro ${
                  mode === "server"
                    ? "border-sky-500 bg-sky-50 text-sky-700"
                    : "border-line text-slate-500 hover:border-slate-400"
                }`}
              >
                Server parse
              </button>
              <button
                type="button"
                onClick={() => setShowCloudPicker(true)}
                className="ml-auto border px-3 py-1.5 text-[11px] font-semibold text-sky-700 border-sky-400 bg-sky-50 hover:bg-sky-100 transition-colors disabled:opacity-50"
                disabled={busy || !writable}
              >
                Import from cloud
              </button>
            </div>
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
                Include Yarn, YD, WVG, Greige, FDFP, Factory Plan or Meeting in the file name
              </span>
              <input
                id="upload-file"
                ref={inputRef}
                type="file"
                accept=".xlsx,.xlsm,.xlsb"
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
                <div className="flex items-baseline justify-between gap-2 text-[11px] text-slate-600">
                  <span className="truncate">{progress.label}</span>
                  <span className="num shrink-0 font-semibold text-ink">
                    {progress.percent === null ? "working" : `${progress.percent}%`}
                  </span>
                </div>
                <div className="mt-1 h-1.5 w-full overflow-hidden bg-slate-100">
                  <div
                    className={`h-full bg-sky-600 transition-[width] duration-300 [transition-timing-function:cubic-bezier(0.16,1,0.3,1)] ${
                      progress.percent === null ? "animate-pulse" : ""
                    }`}
                    style={{ width: `${progress.percent ?? 100}%` }}
                  />
                </div>
                <div className="mt-1 flex items-baseline justify-between gap-2 text-[10px] text-slate-500">
                  <span className="num truncate">{progress.detail ?? ""}</span>
                  <span className="num shrink-0">{progress.eta ?? ""}</span>
                </div>
              </div>
            ) : null}

            {mode === "server" && preview ? (
              <div className="mt-3 border border-line">
                <div className="flex flex-wrap items-baseline justify-between gap-2 border-b border-line px-3 py-2">
                  <p className="text-[11px] font-semibold text-ink">
                    Parsed sample · {stageLabel(preview.source)}
                  </p>
                  <p className="num text-[10px] text-slate-500">
                    {formatQty(preview.total_rows)} rows
                    {preview.skipped ? ` · ${formatQty(preview.skipped)} skipped` : ""}
                    {preview.truncated ? " · showing first 20" : ""}
                  </p>
                </div>
                <div className="max-h-56 overflow-auto">
                  <table className="table-base text-[10px]">
                    <thead>
                      <tr>
                        {preview.columns.slice(0, 6).map((column) => (
                          <th key={column}>{column.replace(/_/g, " ")}
</th>
                        ))}
                      </tr>
                    </thead>
                    <tbody>
                      {preview.rows.map((row, index) => (
                        <tr key={index}>
                          {preview.columns.slice(0, 6).map((column) => (
                            <td key={column} className="max-w-[130px] truncate">
                              {String(row[column] ?? "")}
                            </td>
                          ))}
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            ) : null}

            {!writable ? (
              <p className="mt-2 border border-line bg-slate-50 px-3 py-2 text-[11px] text-slate-600">
                Your {ROLE_LABELS[role]} role can review uploads but cannot add data.
                Ask an admin for a role that can upload.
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

      {showCloudPicker && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4">
          <div className="max-h-[90vh] w-full max-w-2xl overflow-hidden rounded-panel border border-line bg-paper shadow-drawer">
            <CloudFilePicker
              onClose={() => setShowCloudPicker(false)}
              onFileSelected={handleCloudFileSelected}
            />
          </div>
        </div>
      )}
    </>
  );
}
