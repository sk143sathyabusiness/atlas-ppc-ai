const quantity = new Intl.NumberFormat("en-US", { maximumFractionDigits: 0 });
const compact = new Intl.NumberFormat("en-US", {
  notation: "compact",
  maximumFractionDigits: 1,
});

export function formatQty(value: number | null | undefined): string {
  if (value === null || value === undefined || Number.isNaN(value)) return "-";
  return quantity.format(Math.round(value));
}

export function formatCompact(value: number | null | undefined): string {
  if (value === null || value === undefined || Number.isNaN(value)) return "-";
  return compact.format(value);
}

export function formatPct(value: number | null | undefined): string {
  if (value === null || value === undefined || Number.isNaN(value)) return "-";
  return `${Math.round(value)}%`;
}

export function formatDate(value: string | null | undefined): string {
  if (!value) return "-";
  const date = new Date(`${value.slice(0, 10)}T00:00:00`);
  if (Number.isNaN(date.getTime())) return value;
  return date.toLocaleDateString("en-GB", {
    day: "2-digit",
    month: "short",
    year: "numeric",
  });
}

export function formatDateTime(value: string | null | undefined): string {
  if (!value) return "-";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return date.toLocaleString("en-GB", {
    day: "2-digit",
    month: "short",
    hour: "2-digit",
    minute: "2-digit",
  });
}

export function weekLabel(isoWeek: string): string {
  const [year, week] = isoWeek.split("-W");
  return week ? `W${week} ${year}` : isoWeek;
}

export const STAGE_LABELS: Record<string, string> = {
  master: "Master plan",
  YARN: "Yarn",
  YD: "Yarn dyeing",
  YD_WVG: "YD weaving",
  GREIGE: "Greige fabric",
  FDFP: "Dyeing / printing",
  CUT_TO_PACK: "Cut to pack",
};

export function stageLabel(source: string): string {
  return STAGE_LABELS[source] ?? source.replace(/_/g, " ").toLowerCase();
}

const STAGE_SLUGS: Record<string, string> = {
  YARN: "yarn",
  YD: "yd",
  YD_WVG: "yd-wvg",
  GREIGE: "greige",
  FDFP: "fdfp",
};

export function stageSlug(source: string): string {
  return STAGE_SLUGS[source] ?? source.toLowerCase().replace(/_/g, "-");
}

export function slugToStage(slug: string): string | null {
  const found = Object.entries(STAGE_SLUGS).find(([, value]) => value === slug);
  return found ? found[0] : null;
}
