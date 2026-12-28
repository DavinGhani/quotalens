import { useState } from "react";

import { formatPct, formatSignedPctPoints } from "../lib/formatters";
import type { ShapDriver, SimulateResponse } from "../types/api";

interface ShapDivergingChartProps {
  baseProbability: number;
  calibratedProbability: number;
  topDrivers: ShapDriver[];
  allDrivers?: ShapDriver[];
  simulation?: SimulateResponse | null;
}

export function ShapDivergingChart({
  baseProbability,
  calibratedProbability,
  topDrivers,
  allDrivers,
  simulation,
}: ShapDivergingChartProps) {
  const [showAll, setShowAll] = useState(false);

  const isSimulated = Boolean(simulation);
  const activeProb = simulation ? simulation.simulated_prob : calibratedProbability;
  const activeBase = simulation ? simulation.base_probability : baseProbability;
  const visibleDrivers = isSimulated
    ? simulation!.simulated_shap_drivers
    : showAll && allDrivers
      ? allDrivers
      : topDrivers;

  const maxAbsImpact = Math.max(5, ...visibleDrivers.map((d) => Math.abs(d.impact_pct)));
  const netDeltaPct = (activeProb - activeBase) * 100;

  return (
    <div className="flex h-full flex-col p-6">
      {/* Header */}
      <div className="flex items-center justify-between gap-3">
        <div className="flex items-center gap-2.5">
          <h2 className="text-[15px] font-semibold tracking-[-0.01em] text-[#0F172A]">
            SHAP Drivers
          </h2>
          {isSimulated && (
            <span className="rounded-md bg-indigo-50 px-2 py-0.5 text-xs font-medium text-[#4F46E5] ring-1 ring-inset ring-indigo-200/80">
              Simulated
            </span>
          )}
        </div>

        {!isSimulated && allDrivers && allDrivers.length > topDrivers.length && (
          <button
            type="button"
            onClick={() => setShowAll((prev) => !prev)}
            className="rounded-lg border border-slate-200 bg-white px-2.5 py-1 text-xs font-medium text-[#475569] transition-colors hover:bg-slate-50 hover:text-[#0F172A] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#2563EB]/30"
          >
            {showAll ? "Top 5" : `All (${allDrivers.length})`}
          </button>
        )}
      </div>

      {/* Probability Bridge */}
      <div className="mt-4 flex flex-wrap items-center justify-between gap-2 rounded-xl bg-[#F8FAFC] px-4 py-3 text-xs">
        <div className="flex flex-wrap items-center gap-2 num-mono">
          <span className="font-sans text-[#64748B]">Base</span>
          <span className="font-semibold text-[#0F172A]">{formatPct(activeBase)}</span>
          <span className="text-slate-300">-&gt;</span>
          <span className="font-sans text-[#64748B]">
            {isSimulated ? "Simulated" : "Prediction"}
          </span>
          <span className="font-semibold text-[#4F46E5]">{formatPct(activeProb)}</span>
          <span
            className={`rounded-md px-1.5 py-0.5 font-semibold ${
              netDeltaPct >= 0
                ? "bg-[#ECFDF5] text-[#059669]"
                : "bg-[#FEF2F2] text-[#DC2626]"
            }`}
          >
            {formatSignedPctPoints(netDeltaPct)}
          </span>
        </div>

        <div className="flex items-center gap-3.5 text-xs text-[#64748B]">
          <span className="inline-flex items-center gap-1.5">
            <span className="h-2 w-2 rounded-xs bg-[#DC2626]" />
            Risk
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="h-2 w-2 rounded-xs bg-[#059669]" />
            Lift
          </span>
        </div>
      </div>

      {/* Diverging Bars */}
      <div
        className={`mt-5 flex-1 ${
          showAll && !isSimulated
            ? "max-h-[340px] space-y-3.5 overflow-y-auto pr-1"
            : "flex flex-col justify-between gap-4"
        }`}
      >
        {visibleDrivers.map((driver) => {
          const isPositive = driver.impact_pct >= 0;
          const widthPct = Math.min(100, (Math.abs(driver.impact_pct) / maxAbsImpact) * 100);

          return (
            <div key={driver.feature} className="space-y-1.5">
              <div className="flex items-baseline justify-between gap-3 text-[13px]">
                <div className="min-w-0 truncate">
                  <span className="font-medium text-[#0F172A]">{driver.label}</span>
                  <span className="ml-1.5 text-xs text-[#64748B]">{driver.display_value}</span>
                </div>
                <span
                  className={`shrink-0 text-xs font-semibold num-mono ${
                    isPositive ? "text-[#059669]" : "text-[#DC2626]"
                  }`}
                >
                  {formatSignedPctPoints(driver.impact_pct)}
                </span>
              </div>

              <div className="relative grid h-2.5 grid-cols-2 items-center rounded-full bg-slate-100">
                <div className="flex h-full justify-end pr-0.5">
                  {!isPositive && (
                    <div
                      className="h-full rounded-l-full bg-[#DC2626] transition-all duration-200"
                      style={{ width: `${Math.max(widthPct, 3)}%` }}
                      title={driver.business_sentence}
                    />
                  )}
                </div>

                <div className="flex h-full justify-start pl-0.5">
                  {isPositive && (
                    <div
                      className="h-full rounded-r-full bg-[#059669] transition-all duration-200"
                      style={{ width: `${Math.max(widthPct, 3)}%` }}
                      title={driver.business_sentence}
                    />
                  )}
                </div>

                <div
                  className="pointer-events-none absolute inset-y-0 left-1/2 w-[1.5px] -translate-x-1/2 bg-slate-400"
                  aria-hidden="true"
                />
              </div>
            </div>
          );
        })}
      </div>

      {/* Axis Footer */}
      <div className="mt-5 flex items-center justify-between border-t border-slate-100 pt-3 text-xs text-[#94A3B8] num-mono">
        <span>-{maxAbsImpact.toFixed(1)}%</span>
        <span>0%</span>
        <span>+{maxAbsImpact.toFixed(1)}%</span>
      </div>
    </div>
  );
}
