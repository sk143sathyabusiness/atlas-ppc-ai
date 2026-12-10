export interface ProgressEstimate {
  percent: number;
  etaMs: number | null;
  speed: number;
}

/**
 * Turns a stream of "done" counters (bytes or rows) into a percentage and a
 * smoothed time estimate. The last two seconds of throughput carry most of the
 * weight so the ETA settles quickly instead of jumping on every event.
 */
export class ProgressMeter {
  private startedAt = Date.now();
  private lastAt = this.startedAt;
  private lastDone = 0;
  private speed = 0;
  private total: number;

  constructor(total: number) {
    this.total = Math.max(0, total);
  }

  get elapsedMs(): number {
    return Date.now() - this.startedAt;
  }

  update(done: number, total?: number): ProgressEstimate {
    const now = Date.now();
    if (total && total > 0) this.total = total;
    const deltaMs = now - this.lastAt;
    const delta = done - this.lastDone;
    if (delta > 0 && deltaMs >= 150) {
      const instant = (delta / deltaMs) * 1000;
      this.speed = this.speed ? this.speed * 0.65 + instant * 0.35 : instant;
      this.lastAt = now;
      this.lastDone = done;
    }
    const percent =
      this.total > 0 ? Math.min(100, Math.round((done / this.total) * 100)) : 0;
    const remaining = Math.max(0, this.total - done);
    const etaMs =
      this.speed > 0 && remaining > 0 ? (remaining / this.speed) * 1000 : null;
    return { percent, etaMs, speed: this.speed };
  }
}

export function formatEta(ms: number | null | undefined): string | null {
  if (ms === null || ms === undefined || !Number.isFinite(ms)) return null;
  const seconds = Math.max(1, Math.round(ms / 1000));
  if (seconds < 60) return `${seconds}s left`;
  const minutes = Math.floor(seconds / 60);
  const rest = seconds % 60;
  if (minutes >= 60) {
    const hours = Math.floor(minutes / 60);
    return rest ? `${hours}h ${minutes % 60}m left` : `${hours}h left`;
  }
  return rest ? `${minutes}m ${rest}s left` : `${minutes}m left`;
}

export function formatBytes(bytes: number | null | undefined): string {
  if (!bytes || !Number.isFinite(bytes) || bytes <= 0) return "0 B";
  const units = ["B", "KB", "MB", "GB"];
  const exp = Math.min(units.length - 1, Math.floor(Math.log(bytes) / Math.log(1024)));
  const value = bytes / 1024 ** exp;
  return `${value >= 10 || exp === 0 ? Math.round(value) : value.toFixed(1)} ${units[exp]}`;
}

export function formatElapsed(ms: number): string {
  const seconds = Math.max(1, Math.round(ms / 1000));
  if (seconds < 60) return `${seconds}s`;
  return `${Math.floor(seconds / 60)}m ${String(seconds % 60).padStart(2, "0")}s`;
}
