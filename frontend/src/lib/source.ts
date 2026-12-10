/** Mirror of backend/services/ingest.source_from_filename. */
export function detectSource(fileName: string): string | null {
  const name = fileName.toLowerCase();
  if (name.includes("factory") && name.includes("plan")) {
    return "FACTORY_PLAN";
  }
  if (name.includes("over all") || name.includes("overall") || name.includes("meeting")) {
    return "master";
  }
  if (name.includes("fdfp") || name.includes("dyeing") || name.includes("printing")) {
    return "FDFP";
  }
  if (name.includes("greige") || name.includes("grey")) {
    return "GREIGE";
  }
  if (name.includes("wvg") || name.includes("weav")) {
    return "YD_WVG";
  }
  if (name.includes("yd") || name.includes("yarn dye")) {
    return "YD";
  }
  if (name.includes("yarn")) {
    return "YARN";
  }
  return null;
}
