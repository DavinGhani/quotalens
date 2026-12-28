import { useEffect, useMemo, useRef, useState } from "react";
import { RotateCcw, Sparkles, TrendingDown, TrendingUp } from "lucide-react";

import { simulateDeal } from "../lib/api";
import {
  formatPct,
  formatSignedPctPoints,
  formatSignedUsd,
} from "../lib/formatters";
import type { DealDetailResponse, SimulateResponse } from "../types/api";
import { RiskBadge } from "./RiskBadge";

interface WhatIfSimulatorProps {
  deal: DealDetailResponse;
  onSimulationChange?: (result: SimulateResponse | null) => void;
}

type PresetId = "fast_track" | "no_competitor" | "full_rescue";

export function WhatIfSimulator({ deal, onSimulationChange }: WhatIfSimulatorProps) {
  const elapsedBounds = deal.slider_bounds.elapsed_days_in_sales_stage ?? {
    min: 0,
    max: 91,
    median: 43,
  };
  const stageChangeBounds = deal.slider_bounds.sales_stage_change_count ?? {
    min: 0,
    max: 8,
    median: 3,
  };
  const amountBounds = deal.slider_bounds.amount_usd ?? {
    min: 1000,
    max: 500000,
    median: 50000,
  };

  const [elapsedDays, setElapsedDays] = useState(deal.elapsed_days_in_sales_stage);
  const [stageChanges, setStageChanges] = useState(deal.sales_stage_change_count);
  const [amountUsd, setAmountUsd] = useState(deal.amount_usd);
  const [routeToMarket, setRouteToMarket] = useState(deal.route_to_market);
  const [competitorType, setCompetitorType] = useState(deal.competitor_type);
  const [activePreset, setActivePreset] = useState<PresetId | null>(null);

  const [simResult, setSimResult] = useState<SimulateResponse | null>(null);
  const [simLoading, setSimLoading] = useState(false);
  const [simError, setSimError] = useState<string | null>(null);

  const abortRef = useRef<AbortController | null>(null);

  useEffect(() => {
    setElapsedDays(deal.elapsed_days_in_sales_stage);
    setStageChanges(deal.sales_stage_change_count);
    setAmountUsd(deal.amount_usd);
    setRouteToMarket(deal.route_to_market);
    setCompetitorType(deal.competitor_type);
    setActivePreset(null);
    setSimResult(null);
    setSimError(null);
    setSimLoading(false);
    onSimulationChange?.(null);
  }, [deal, onSimulationChange]);

  const hasChanges = useMemo(() => {
    return (
      elapsedDays !== deal.elapsed_days_in_sales_stage ||
      stageChanges !== deal.sales_stage_change_count ||
      Math.round(amountUsd) !== Math.round(deal.amount_usd) ||
      routeToMarket !== deal.route_to_market ||
      competitorType !== deal.competitor_type
    );
  }, [elapsedDays, stageChanges, amountUsd, routeToMarket, competitorType, deal]);

  useEffect(() => {
    if (!hasChanges) {
      abortRef.current?.abort();
      setSimResult(null);
      setSimLoading(false);
      setSimError(null);
      onSimulationChange?.(null);
      return;
    }

    const timer = window.setTimeout(() => {
      abortRef.current?.abort();
      const controller = new AbortController();
      abortRef.current = controller;

      setSimLoading(true);
      setSimError(null);

      simulateDeal(
        deal.deal_id,
        {
          elapsed_days_in_sales_stage: elapsedDays,
          sales_stage_change_count: stageChanges,
          amount_usd: Math.max(100, amountUsd),
          route_to_market: routeToMarket,
          competitor_type: competitorType,
        },
        controller.signal,
      )
        .then((res) => {
          setSimResult(res);
          setSimLoading(false);
          onSimulationChange?.(res);
        })
        .catch((err: unknown) => {
          if (err instanceof DOMException && err.name === "AbortError") {
            return;
          }
          setSimError(err instanceof Error ? err.message : "Simulation request failed.");
          setSimLoading(false);
        });
    }, 200);

    return () => {
      window.clearTimeout(timer);
    };
  }, [
    hasChanges,
    deal.deal_id,
    elapsedDays,
    stageChanges,
    amountUsd,
    routeToMarket,
    competitorType,
    onSimulationChange,
  ]);

  const rtmOptions = deal.categorical_options.route_to_market ?? [deal.route_to_market];
  const compOptions = deal.categorical_options.competitor_type ?? [deal.competitor_type];

  const handleReset = () => {
    setElapsedDays(deal.elapsed_days_in_sales_stage);
    setStageChanges(deal.sales_stage_change_count);
    setAmountUsd(deal.amount_usd);
    setRouteToMarket(deal.route_to_market);
    setCompetitorType(deal.competitor_type);
    setActivePreset(null);
    setSimResult(null);
    setSimError(null);
    onSimulationChange?.(null);
  };

  const applyPreset = (preset: PresetId) => {
    setActivePreset(preset);

    if (preset === "fast_track") {
      const targetDays =
        deal.elapsed_days_in_sales_stage > 4
          ? Math.max(elapsedBounds.min, Math.round(deal.elapsed_days_in_sales_stage * 0.5))
          : elapsedBounds.min;
      setElapsedDays(targetDays);
      setStageChanges(deal.sales_stage_change_count);
      setAmountUsd(deal.amount_usd);
      setRouteToMarket(deal.route_to_market);
      setCompetitorType(deal.competitor_type);
      return;
    }

    if (preset === "no_competitor") {
      const preferredComp = compOptions.includes("None") ? "None" : compOptions[0];
      setElapsedDays(deal.elapsed_days_in_sales_stage);
      setStageChanges(deal.sales_stage_change_count);
      setAmountUsd(deal.amount_usd);
      setRouteToMarket(deal.route_to_market);
      setCompetitorType(preferredComp);
      return;
    }

    // full_rescue: combine faster stage velocity, low churn, cleared competitor, optimal channel
    const rescueDays = Math.min(
      Math.max(elapsedBounds.min, Math.round(deal.elapsed_days_in_sales_stage * 0.4)),
      14,
    );
    const rescueChanges = Math.min(deal.sales_stage_change_count, 2);
    const rescueComp = compOptions.includes("None") ? "None" : compOptions[0];
    const rescueChannel = rtmOptions.includes("Reseller")
      ? "Reseller"
      : deal.route_to_market;

    setElapsedDays(rescueDays);
    setStageChanges(rescueChanges);
    setAmountUsd(deal.amount_usd);
    setRouteToMarket(rescueChannel);
    setCompetitorType(rescueComp);
  };

  const baselineProb = simResult ? simResult.baseline_prob : deal.calibrated_probability;
  const simulatedProb = simResult ? simResult.simulated_prob : deal.calibrated_probability;
  const deltaProbPct = simResult ? simResult.delta_prob_pct : 0;
  const deltaExpectedRev = simResult ? simResult.delta_expected_revenue : 0;
  const simulatedTier = simResult ? simResult.simulated_risk_tier : deal.risk_tier;
  const isGain = deltaProbPct >= 0;

  const effectiveAmountMax = Math.max(amountBounds.max, Math.ceil(deal.amount_usd));
  const effectiveElapsedMax = Math.max(elapsedBounds.max, deal.elapsed_days_in_sales_stage);
  const effectiveStageMax = Math.max(stageChangeBounds.max, deal.sales_stage_change_count);

  const presets: { id: PresetId; label: string }[] = [
    { id: "fast_track", label: "Cut Days -50%" },
    { id: "no_competitor", label: "No Competitor" },
    { id: "full_rescue", label: "Full Rescue" },
  ];

  return (
    <div className="flex h-full flex-col p-6">
      <div className="flex items-center justify-between gap-3">
        <h2 className="text-[15px] font-semibold tracking-[-0.01em] text-[#0F172A]">
          What-If Simulator
        </h2>

        <button
          type="button"
          onClick={handleReset}
          disabled={!hasChanges}
          className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-2.5 py-1 text-xs font-medium text-[#475569] transition-colors hover:bg-slate-50 hover:text-[#0F172A] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#2563EB]/30 disabled:cursor-not-allowed disabled:opacity-40"
        >
          <RotateCcw className="h-3.5 w-3.5" />
          <span>Reset</span>
        </button>
      </div>

      {/* Live Comparison Strip */}
      <div
        className={`mt-4 rounded-xl px-4 py-3.5 ring-1 ring-inset transition-colors ${
          !hasChanges
            ? "bg-[#F8FAFC] ring-slate-200/80"
            : isGain
              ? "bg-[#ECFDF5]/65 ring-emerald-200/80"
              : "bg-[#FEF2F2]/65 ring-red-200/80"
        }`}
      >
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex flex-wrap items-center gap-2 text-sm num-mono">
            <span className="font-sans text-xs text-[#64748B]">Baseline</span>
            <span className="font-semibold text-[#0F172A]">{formatPct(baselineProb)}</span>
            <span className="text-slate-300">-&gt;</span>
            <span className="font-sans text-xs text-[#64748B]">Simulated</span>
            <span className="text-base font-bold text-[#4F46E5]">{formatPct(simulatedProb)}</span>
            <RiskBadge tier={simulatedTier} />
          </div>

          {simLoading && (
            <span className="text-xs font-medium text-[#2563EB]">Recalculating...</span>
          )}
        </div>

        <div className="mt-2 flex flex-wrap items-center gap-3 text-xs num-mono">
          <span
            className={`inline-flex items-center gap-1 font-semibold ${
              !hasChanges ? "text-[#64748B]" : isGain ? "text-[#059669]" : "text-[#DC2626]"
            }`}
          >
            {hasChanges &&
              (isGain ? (
                <TrendingUp className="h-3.5 w-3.5" />
              ) : (
                <TrendingDown className="h-3.5 w-3.5" />
              ))}
            {formatSignedPctPoints(deltaProbPct)} win prob
          </span>
          <span className="text-slate-300">|</span>
          <span
            className={`font-semibold ${
              !hasChanges
                ? "text-[#64748B]"
                : deltaExpectedRev >= 0
                  ? "text-[#059669]"
                  : "text-[#DC2626]"
            }`}
          >
            {formatSignedUsd(deltaExpectedRev)} Expected Rev
          </span>
        </div>
      </div>

      {/* Quick Scenario Presets */}
      <div className="mt-3.5 flex flex-wrap items-center gap-2" role="group" aria-label="Quick scenario presets">
        <span className="inline-flex items-center gap-1 text-xs font-medium text-[#64748B]">
          <Sparkles className="h-3.5 w-3.5 text-[#4F46E5]" />
          Presets:
        </span>
        {presets.map((preset) => {
          const isSelected = activePreset === preset.id && hasChanges;
          return (
            <button
              key={preset.id}
              type="button"
              onClick={() => applyPreset(preset.id)}
              className={`rounded-lg px-2.5 py-1 text-xs font-medium ring-1 ring-inset transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#2563EB]/30 ${
                isSelected
                  ? "bg-blue-50 text-[#2563EB] ring-blue-300"
                  : "bg-white text-[#475569] ring-slate-200 hover:bg-slate-50 hover:text-[#0F172A]"
              }`}
            >
              {preset.label}
            </button>
          );
        })}
      </div>

      {simError && (
        <div className="mt-3 rounded-lg border border-red-200 bg-[#FEF2F2] px-3 py-2 text-xs text-[#DC2626]">
          {simError}
        </div>
      )}

      {/* Sliders & Categorical Controls */}
      <div className="mt-4 flex flex-1 flex-col justify-between gap-4">
        <div className="space-y-4">
          <div>
            <div className="mb-2 flex items-center justify-between text-[13px]">
              <label htmlFor="sim-elapsed-days" className="font-medium text-[#0F172A]">
                Elapsed Days in Stage
              </label>
              <span className="text-xs font-semibold text-[#0F172A] num-mono">
                {elapsedDays} days
              </span>
            </div>
            <input
              id="sim-elapsed-days"
              type="range"
              min={elapsedBounds.min}
              max={effectiveElapsedMax}
              step={1}
              value={elapsedDays}
              onChange={(e) => {
                setActivePreset(null);
                setElapsedDays(Number(e.target.value));
              }}
              className="quotalens-slider"
            />
          </div>

          <div>
            <div className="mb-2 flex items-center justify-between text-[13px]">
              <label htmlFor="sim-stage-changes" className="font-medium text-[#0F172A]">
                Stage Change Count
              </label>
              <span className="text-xs font-semibold text-[#0F172A] num-mono">
                {stageChanges} changes
              </span>
            </div>
            <input
              id="sim-stage-changes"
              type="range"
              min={stageChangeBounds.min}
              max={effectiveStageMax}
              step={1}
              value={stageChanges}
              onChange={(e) => {
                setActivePreset(null);
                setStageChanges(Number(e.target.value));
              }}
              className="quotalens-slider"
            />
          </div>

          <div>
            <div className="mb-2 flex items-center justify-between gap-2 text-[13px]">
              <label htmlFor="sim-amount-input" className="font-medium text-[#0F172A]">
                Deal Amount (USD)
              </label>
              <div className="flex items-center gap-1">
                <span className="text-xs text-[#64748B] num-mono">$</span>
                <input
                  id="sim-amount-input"
                  type="number"
                  min={amountBounds.min}
                  max={effectiveAmountMax}
                  step={1000}
                  value={Math.round(amountUsd)}
                  onChange={(e) => {
                    const parsed = Number(e.target.value);
                    if (Number.isFinite(parsed) && parsed > 0) {
                      setActivePreset(null);
                      setAmountUsd(parsed);
                    }
                  }}
                  className="h-8 w-28 rounded-lg border border-slate-200 bg-white px-2.5 text-right text-xs font-semibold text-[#0F172A] num-mono focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#2563EB]/30"
                />
              </div>
            </div>
            <input
              type="range"
              aria-label="Deal Amount USD slider"
              min={amountBounds.min}
              max={effectiveAmountMax}
              step={1000}
              value={Math.min(effectiveAmountMax, Math.max(amountBounds.min, amountUsd))}
              onChange={(e) => {
                setActivePreset(null);
                setAmountUsd(Number(e.target.value));
              }}
              className="quotalens-slider"
            />
          </div>
        </div>

        <div className="grid grid-cols-1 gap-3 border-t border-slate-100 pt-4 sm:grid-cols-2">
          <label className="flex flex-col gap-1.5 text-xs font-medium text-[#475569]">
            <span>Route to Market</span>
            <select
              value={routeToMarket}
              onChange={(e) => {
                setActivePreset(null);
                setRouteToMarket(e.target.value);
              }}
              className="h-9 rounded-lg border border-slate-200 bg-white px-3 text-[13px] font-medium text-[#0F172A] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#2563EB]/30"
            >
              {rtmOptions.map((opt) => (
                <option key={opt} value={opt}>
                  {opt}
                </option>
              ))}
            </select>
          </label>

          <label className="flex flex-col gap-1.5 text-xs font-medium text-[#475569]">
            <span>Competitor Type</span>
            <select
              value={competitorType}
              onChange={(e) => {
                setActivePreset(null);
                setCompetitorType(e.target.value);
              }}
              className="h-9 rounded-lg border border-slate-200 bg-white px-3 text-[13px] font-medium text-[#0F172A] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#2563EB]/30"
            >
              {compOptions.map((opt) => (
                <option key={opt} value={opt}>
                  {opt}
                </option>
              ))}
            </select>
          </label>
        </div>
      </div>
    </div>
  );
}
