/**
 * Number, currency, percentage, and date formatters for tabular UI displays.
 * Strictly avoids em-dash (U+2014) and en-dash (U+2013).
 */

const usdFullFormatter = new Intl.NumberFormat("en-US", {
  style: "currency",
  currency: "USD",
  maximumFractionDigits: 0,
});

const usdCompactFormatter = new Intl.NumberFormat("en-US", {
  style: "currency",
  currency: "USD",
  notation: "compact",
  maximumFractionDigits: 1,
});

export function formatUsd(amount: number, compact = false): string {
  if (!Number.isFinite(amount)) {
    return "$0";
  }
  if (compact && Math.abs(amount) >= 1_000_000) {
    return usdCompactFormatter.format(amount);
  }
  return usdFullFormatter.format(amount);
}

export function formatSignedUsd(amount: number): string {
  if (!Number.isFinite(amount) || amount === 0) {
    return "$0";
  }
  const sign = amount > 0 ? "+" : "-";
  return `${sign}${usdFullFormatter.format(Math.abs(amount))}`;
}

export function formatAxisUsd(amount: number): string {
  if (!Number.isFinite(amount)) {
    return "$0";
  }
  const absVal = Math.abs(amount);
  const sign = amount < 0 ? "-" : "";
  if (absVal >= 1_000_000) {
    return `${sign}$${(absVal / 1_000_000).toFixed(1)}M`;
  }
  if (absVal >= 1_000) {
    return `${sign}$${Math.round(absVal / 1_000)}k`;
  }
  return `${sign}$${Math.round(absVal)}`;
}

export function formatPct(probability01: number, digits = 1): string {
  if (!Number.isFinite(probability01)) {
    return "0.0%";
  }
  return `${(probability01 * 100).toFixed(digits)}%`;
}

export function formatSignedPctPoints(points: number, digits = 1): string {
  if (!Number.isFinite(points)) {
    return "0.0%";
  }
  const sign = points > 0 ? "+" : "";
  return `${sign}${points.toFixed(digits)}%`;
}

export function formatDateShort(isoString: string): string {
  if (!isoString) {
    return "-";
  }
  const parsed = new Date(isoString);
  if (Number.isNaN(parsed.getTime())) {
    return isoString;
  }
  return parsed.toLocaleDateString("en-US", {
    year: "numeric",
    month: "short",
    day: "2-digit",
  });
}

export function formatTimestamp(isoString: string): string {
  if (!isoString) {
    return "-";
  }
  const parsed = new Date(isoString);
  if (Number.isNaN(parsed.getTime())) {
    return isoString;
  }
  const yyyy = parsed.getFullYear();
  const mm = String(parsed.getMonth() + 1).padStart(2, "0");
  const dd = String(parsed.getDate()).padStart(2, "0");
  const hh = String(parsed.getHours()).padStart(2, "0");
  const min = String(parsed.getMinutes()).padStart(2, "0");
  const sec = String(parsed.getSeconds()).padStart(2, "0");
  return `${yyyy}-${mm}-${dd} ${hh}:${min}:${sec}`;
}

export function downloadTextFile(filename: string, content: string, mime = "text/csv;charset=utf-8"): void {
  const blob = new Blob([content], { type: mime });
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = filename;
  document.body.appendChild(anchor);
  anchor.click();
  document.body.removeChild(anchor);
  URL.revokeObjectURL(url);
}
