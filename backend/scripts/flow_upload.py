#!/usr/bin/env python3
"""Local upload page: select the three workbooks and build the data flow + graph.

Run:
    .venv/Scripts/python.exe backend/scripts/flow_upload.py

Then open http://127.0.0.1:8765 and upload the three Excel files:
    YD Fabrics Status.xlsx
    FDFP STATUS.xlsx
    OVER ALL FACTORY PLAN.xlsx  (may be .xlsb with an .xlsx name)

The page reads all sheets of every uploaded file, writes the outputs into
``data_flow/`` (flow_map.json, DATA_FLOW.md, sheet_flow_tracking.xlsx and the
interactive order_flow_tree.html) and opens the graph report automatically.
No third-party web server is needed; only the Python standard library.
"""
from __future__ import annotations

import argparse
import base64
import json
import re
import sys
import threading
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parent))
from data_flow_tracker import build_tracker, write_outputs  # type: ignore

OUT_DIR = ROOT / "data_flow"
UPLOAD_DIR = OUT_DIR / "uploads"
LOCK = threading.Lock()
ALLOWED_EXT = {".xlsx", ".xlsm", ".xlsb"}
MAX_FILE_BYTES = 80 * 1024 * 1024
MAX_BODY_BYTES = 260 * 1024 * 1024

PAGE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Upload workbooks · Order flow</title>
<style>
  * { box-sizing: border-box; }
  body { margin: 0; font-family: "Segoe UI", system-ui, -apple-system, Arial, sans-serif; background: #f5faf7; color: #16302b; }
  .wrap { max-width: 760px; margin: 0 auto; padding: 34px 20px 60px; }
  h1 { font-size: 22px; margin: 0 0 6px; }
  p { font-size: 13.5px; color: #475569; line-height: 1.55; margin: 0 0 14px; }
  .card { background: #fff; border: 1px solid #dfede7; border-radius: 14px; padding: 20px; box-shadow: 0 1px 2px rgba(22,48,43,0.05); }
  .drop { border: 1.6px dashed #b9d3ca; border-radius: 12px; padding: 26px 18px; text-align: center; background: #f8fcfa; }
  .drop input { display: none; }
  .btn { display: inline-block; border: 0; border-radius: 999px; padding: 10px 18px; font-size: 13.5px; font-weight: 600; cursor: pointer; }
  .btn-primary { background: #0f8a74; color: #fff; }
  .btn-primary:disabled { background: #9fc9bf; cursor: not-allowed; }
  .btn-ghost { background: #eef8f4; color: #0f8a74; border: 1px solid #cfe6de; }
  .files { list-style: none; padding: 0; margin: 14px 0 0; font-size: 12.5px; }
  .files li { padding: 7px 10px; border: 1px solid #e6f0ec; border-radius: 8px; margin-bottom: 6px; display: flex; justify-content: space-between; gap: 10px; background: #fbfefd; }
  .files .sz { color: #64748b; white-space: nowrap; }
  .row { display: flex; gap: 10px; align-items: center; margin-top: 16px; flex-wrap: wrap; }
  #status { font-size: 13px; margin-top: 14px; min-height: 20px; }
  .ok { color: #0f8a74; font-weight: 600; }
  .err { color: #b3261e; font-weight: 600; white-space: pre-wrap; }
  .hint { font-size: 12px; color: #64748b; margin-top: 4px; }
</style>
</head>
<body>
<div class="wrap">
  <h1>Upload the three workbooks</h1>
  <p>Select <b>YD Fabrics Status.xlsx</b>, <b>FDFP STATUS.xlsx</b> and <b>OVER ALL FACTORY PLAN.xlsx</b>.
  The page reads every sheet, builds the data flow and opens the graph automatically.</p>
  <div class="card">
    <div class="drop">
      <input id="files" type="file" multiple accept=".xlsx,.xlsm,.xlsb">
      <button type="button" class="btn btn-ghost" id="pick">Choose files</button>
      <div class="hint">All three files can be selected at once. File names can change; content is detected.</div>
      <ul class="files" id="list"></ul>
    </div>
    <div class="row">
      <button type="button" class="btn btn-primary" id="run" disabled>Build data flow and graph</button>
      <span id="status"></span>
    </div>
  </div>
</div>
<script>
(function () {
  var input = document.getElementById("files");
  var list = document.getElementById("list");
  var run = document.getElementById("run");
  var status = document.getElementById("status");
  var chosen = [];

  function fmtSize(n) {
    if (n > 1048576) return (n / 1048576).toFixed(1) + " MB";
    if (n > 1024) return Math.round(n / 1024) + " KB";
    return n + " B";
  }
  function showList() {
    list.innerHTML = "";
    chosen.forEach(function (file) {
      var li = document.createElement("li");
      li.innerHTML = "<span>" + file.name.replace(/[<>&]/g, "") + "</span><span class='sz'>" + fmtSize(file.size) + "</span>";
      list.appendChild(li);
    });
    run.disabled = chosen.length === 0;
  }
  document.getElementById("pick").addEventListener("click", function () { input.click(); });
  input.addEventListener("change", function () {
    chosen = Array.prototype.slice.call(input.files || []);
    showList();
    status.textContent = "";
  });
  function readBase64(file) {
    return new Promise(function (resolve, reject) {
      var reader = new FileReader();
      reader.onload = function () {
        var text = String(reader.result || "");
        var comma = text.indexOf(",");
        resolve({ name: file.name, data: comma >= 0 ? text.slice(comma + 1) : text });
      };
      reader.onerror = function () { reject(new Error("Could not read " + file.name)); };
      reader.readAsDataURL(file);
    });
  }
  run.addEventListener("click", function () {
    if (!chosen.length) return;
    run.disabled = true;
    status.className = "";
    status.textContent = "Reading " + chosen.length + " file(s)...";
    Promise.all(chosen.map(readBase64)).then(function (payloadFiles) {
      status.textContent = "Building data flow and graph. This can take up to a minute...";
      return fetch("/api/run", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ files: payloadFiles })
      });
    }).then(function (response) {
      return response.json();
    }).then(function (data) {
      if (!data.ok) throw new Error(data.error || "Build failed");
      status.className = "ok";
      status.textContent = "Done. " + data.message + " Opening report...";
      window.location.href = "/report?t=" + Date.now();
    }).catch(function (err) {
      run.disabled = false;
      status.className = "err";
      status.textContent = err.message || String(err);
    });
  });
})();
</script>
</body>
</html>
"""


def _safe_name(name: str) -> str:
    base = Path(str(name or "upload.xlsx")).name
    base = re.sub(r"[^A-Za-z0-9._ ()-]", "_", base).strip() or "upload.xlsx"
    return base[:120]


def run_build(files: list[dict[str, Any]]) -> dict[str, Any]:
    with LOCK:
        if not files:
            return {"ok": False, "error": "No file was uploaded."}
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        target = UPLOAD_DIR / stamp
        target.mkdir(parents=True, exist_ok=True)
        saved: list[Path] = []
        for entry in files:
            name = _safe_name(entry.get("name", ""))
            suffix = Path(name).suffix.lower()
            if suffix not in ALLOWED_EXT:
                return {"ok": False, "error": f"Unsupported file type: {name}. Use .xlsx, .xlsm or .xlsb."}
            raw = entry.get("data") or ""
            try:
                blob = base64.b64decode(raw, validate=False)
            except Exception:
                return {"ok": False, "error": f"Could not decode {name}."}
            if not blob:
                return {"ok": False, "error": f"{name} is empty."}
            if len(blob) > MAX_FILE_BYTES:
                return {"ok": False, "error": f"{name} is larger than 80 MB."}
            path = target / name
            path.write_bytes(blob)
            saved.append(path)
        try:
            payload = build_tracker(files=saved)
        except Exception as exc:
            return {"ok": False, "error": f"Could not read the workbooks: {exc}"}
        if not payload.get("workbooks"):
            return {
                "ok": False,
                "error": "No reference workbook was recognised. Upload the YD Fabrics Status, "
                         "FDFP STATUS and OVER ALL FACTORY PLAN workbooks.",
            }
        try:
            write_outputs(payload, OUT_DIR)
        except Exception as exc:
            return {"ok": False, "error": f"Could not write the report: {exc}"}
        summary = payload["summary"]
        message = (
            f"{summary['workbooks']} workbooks, {summary['sheets']} sheets, "
            f"{summary['records']:,} records, {summary['distinct_orders']:,} orders."
        )
        return {"ok": True, "message": message, "summary": summary}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt: str, *args: Any) -> None:  # keep console quiet
        return

    def _send(self, code: int, body: bytes, content_type: str) -> None:
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:  # noqa: N802
        path = self.path.split("?", 1)[0]
        if path in ("/", "/index.html"):
            self._send(200, PAGE.encode("utf-8"), "text/html; charset=utf-8")
            return
        if path == "/report":
            report = OUT_DIR / "order_flow_tree.html"
            if not report.exists():
                self._send(404, b"No report yet. Upload the three workbooks first.", "text/plain; charset=utf-8")
                return
            self._send(200, report.read_bytes(), "text/html; charset=utf-8")
            return
        if path == "/health":
            self._send(200, b'{"ok":true}', "application/json")
            return
        self._send(404, b"Not found", "text/plain; charset=utf-8")

    def do_POST(self) -> None:  # noqa: N802
        if self.path.split("?", 1)[0] != "/api/run":
            self._send(404, b"Not found", "text/plain; charset=utf-8")
            return
        try:
            length = int(self.headers.get("Content-Length") or 0)
            if length <= 0 or length > MAX_BODY_BYTES:
                self._send(400, json.dumps({"ok": False, "error": "Upload is empty or too large."}).encode(), "application/json")
                return
            body = self.rfile.read(length)
            data = json.loads(body.decode("utf-8"))
            result = run_build(data.get("files") or [])
        except Exception as exc:
            result = {"ok": False, "error": f"Request failed: {exc}"}
        self._send(200, json.dumps(result).encode("utf-8"), "application/json")


def main() -> int:
    parser = argparse.ArgumentParser(description="Upload three workbooks and build the order flow graph")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    server = ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    print(f"Open http://127.0.0.1:{args.port} and upload the three workbooks.")
    print("Press Ctrl+C to stop.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
