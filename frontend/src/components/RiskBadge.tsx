import type { RiskTier } from "../types/api";

interface RiskBadgeProps {
  tier: RiskTier;
  size?: "sm" | "md";
}

export function RiskBadge({ tier, size = "sm" }: RiskBadgeProps) {
  const normalized = tier.toLowerCase();

  let colorClasses = "bg-[#FEF2F2] text-[#DC2626] ring-red-200/70";
  let dotClass = "bg-[#DC2626]";

  if (normalized === "healthy") {
    colorClasses = "bg-[#ECFDF5] text-[#059669] ring-emerald-200/70";
    dotClass = "bg-[#059669]";
  } else if (normalized === "watchlist") {
    colorClasses = "bg-[#FFFBEB] text-[#D97706] ring-amber-200/70";
    dotClass = "bg-[#D97706]";
  }

  const sizeClasses =
    size === "md" ? "px-2.5 py-1 text-xs font-semibold" : "px-2 py-0.5 text-xs font-medium";

  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-md ring-1 ring-inset whitespace-nowrap ${colorClasses} ${sizeClasses}`}
    >
      <span className={`h-1.5 w-1.5 rounded-full ${dotClass}`} aria-hidden="true" />
      <span>{tier}</span>
    </span>
  );
}

interface StatusBadgeProps {
  status: string;
}

export function SyncStatusBadge({ status }: StatusBadgeProps) {
  const upper = status.toUpperCase();
  let classes = "bg-slate-100 text-slate-700 ring-slate-200/80";

  if (upper === "SYNCED" || upper === "SENT") {
    classes = "bg-[#ECFDF5] text-[#059669] ring-emerald-200/70";
  } else if (upper === "DRY_RUN_LOGGED") {
    classes = "bg-[#FFFBEB] text-[#D97706] ring-amber-200/70";
  } else if (upper === "DUPLICATE_SKIPPED") {
    classes = "bg-blue-50 text-[#2563EB] ring-blue-200/70";
  } else if (upper === "FAILED") {
    classes = "bg-[#FEF2F2] text-[#DC2626] ring-red-200/70";
  }

  return (
    <span
      className={`inline-flex items-center rounded-md px-2 py-0.5 text-xs font-medium ring-1 ring-inset num-mono whitespace-nowrap ${classes}`}
    >
      {upper}
    </span>
  );
}
