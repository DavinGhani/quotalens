import { useCallback, useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import {
  ArrowRight,
  ChevronLeft,
  ChevronRight,
  RotateCcw,
  TrendingDown,
  TrendingUp,
} from "lucide-react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

import { RiskBadge } from "../components/RiskBadge";
import {
  KpiGridSkeleton,
  OverviewChartsSkeleton,
  TableSkeleton,
} from "../components/Skeletons";
import { fetchDeals, fetchOverview } from "../lib/api";
import {
  formatAxisUsd,
  formatPct,
  formatSignedPctPoints,
  formatSignedUsd,
  formatUsd,
} from "../lib/formatters";
import type { DealSummary, OverviewResponse } from "../types/api";

const RISK_BAR_COLORS: Record<string, string> = {
  Healthy: "bg-[#059669]",
  Watchlist: "bg-[#D97706]",
  "High Risk": "bg-[#DC2626]",
};

interface StageTooltipPayload {
  payload: {
    stage: string;
    deal_count: number;
    crm_weighted_usd: number;
    ml_calibrated_usd: number;
    forecast_gap_usd: number;
  };
}

function StageForecastTooltip({
  active,
  payload,
}: {
  active?: boolean;
  payload?: StageTooltipPayload[];
}) {
  if (!active || !payload || payload.length === 0) {
    return null;
  }
  const row = payload[0].payload;
  const gapPositive = row.forecast_gap_usd >= 0;

  return (
    <div className="rounded-xl border border-slate-200 bg-white p-3.5 text-xs shadow-lg">
      <div className="flex items-center justify-between gap-5 border-b border-slate-100 pb-2">
        <span className="font-semibold text-[#0F172A]">{row.stage}</span>
        <span className="text-[#64748B] num-mono">{row.deal_count} deals</span>
      </div>
      <div className="mt-2 space-y-1.5">
        <div className="flex items-center justify-between gap-6">
          <span className="inline-flex items-center gap-1.5 text-[#475569]">
            <span className="h-2 w-2 rounded-xs bg-[#CBD5E1]" />
            CRM Weighted
          </span>
          <span className="font-semibold text-[#0F172A] num-mono">
            {formatUsd(row.crm_weighted_usd)}
          </span>
        </div>
        <div className="flex items-center justify-between gap-6">
          <span className="inline-flex items-center gap-1.5 text-[#475569]">
            <span className="h-2 w-2 rounded-xs bg-[#4F46E5]" />
            ML Calibrated
          </span>
          <span className="font-semibold text-[#4F46E5] num-mono">
            {formatUsd(row.ml_calibrated_usd)}
          </span>
        </div>
        <div className="flex items-center justify-between gap-6 border-t border-slate-100 pt-1.5">
          <span className="text-[#475569]">Forecast Gap</span>
          <span
            className={`font-semibold num-mono ${
              gapPositive ? "text-[#059669]" : "text-[#DC2626]"
            }`}
          >
            {formatSignedUsd(row.forecast_gap_usd)}
          </span>
        </div>
      </div>
    </div>
  );
}

export function ExecutiveOverviewPage() {
  const navigate = useNavigate();
  const [region, setRegion] = useState<string>("");
  const [routeToMarket, setRouteToMarket] = useState<string>("");
  const [riskTier, setRiskTier] = useState<string>("");
  const [selectedStage, setSelectedStage] = useState<string>("");

  const [data, setData] = useState<OverviewResponse | null>(null);
  const [stageFilteredDeals, setStageFilteredDeals] = useState<DealSummary[] | null>(null);
  const [stageDealsLoading, setStageDealsLoading] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const tableScrollRef = useRef<HTMLDivElement | null>(null);
  const [canScrollLeft, setCanScrollLeft] = useState(false);
  const [canScrollRight, setCanScrollRight] = useState(false);

  const updateScrollButtons = useCallback(() => {
    const el = tableScrollRef.current;
    if (!el) {
      setCanScrollLeft(false);
      setCanScrollRight(false);
      return;
    }
    setCanScrollLeft(el.scrollLeft > 4);
    setCanScrollRight(el.scrollLeft + el.clientWidth < el.scrollWidth - 4);
  }, []);

  const slideTable = (direction: "left" | "right") => {
    const el = tableScrollRef.current;
    if (!el) {
      return;
    }
    const delta = direction === "right" ? 320 : -320;
    el.scrollBy({ left: delta, behavior: "smooth" });
  };

  useEffect(() => {
    updateScrollButtons();
    const onResize = () => updateScrollButtons();
    window.addEventListener("resize", onResize);
    return () => window.removeEventListener("resize", onResize);
  }, [data, stageFilteredDeals, updateScrollButtons]);

  const hasActiveFilters = Boolean(region || routeToMarket || riskTier || selectedStage);

  useEffect(() => {
    let active = true;
    setLoading(true);
    setError(null);

    fetchOverview({
      region: region || undefined,
      route_to_market: routeToMarket || undefined,
      risk_tier: riskTier || undefined,
    })
      .then((res) => {
        if (active) {
          setData(res);
          setLoading(false);
        }
      })
      .catch((err: unknown) => {
        if (active) {
          setError(err instanceof Error ? err.message : "Failed to load overview data.");
          setLoading(false);
        }
      });

    return () => {
      active = false;
    };
  }, [region, routeToMarket, riskTier]);

  useEffect(() => {
    if (!selectedStage) {
      setStageFilteredDeals(null);
      setStageDealsLoading(false);
      return;
    }
    let active = true;
    setStageDealsLoading(true);
    fetchDeals({
      region: region || undefined,
      route_to_market: routeToMarket || undefined,
      risk_tier: riskTier || undefined,
      crm_stage: selectedStage,
      sort_by: "revenue_at_risk_desc",
      page: 1,
      limit: 10,
    })
      .then((res) => {
        if (active) {
          setStageFilteredDeals(res.items);
          setStageDealsLoading(false);
        }
      })
      .catch(() => {
        if (active) {
          setStageFilteredDeals([]);
          setStageDealsLoading(false);
        }
      });

    return () => {
      active = false;
    };
  }, [selectedStage, region, routeToMarket, riskTier]);

  const handleResetFilters = () => {
    setRegion("");
    setRouteToMarket("");
    setRiskTier("");
    setSelectedStage("");
  };

  const toggleStageFilter = (stageName: string) => {
    setSelectedStage((prev) => (prev === stageName ? "" : stageName));
  };

  const visiblePriorityDeals = selectedStage
    ? (stageFilteredDeals ?? [])
    : (data?.priority_deals ?? []);

  const kpis = data?.kpis;
  const gapIsPositive = (kpis?.forecast_gap_usd ?? 0) >= 0;
  const riskSharePct =
    kpis && kpis.total_open_pipeline_usd > 0
      ? (kpis.revenue_at_risk_usd / kpis.total_open_pipeline_usd) * 100
      : 0;

  return (
    <div className="space-y-6">
      {/* Inline Scope & Filter Bar (Clean, borderless canvas row - no extra nested box) */}
      <section
        aria-label="Pipeline filters"
        className="flex flex-wrap items-center justify-between gap-3"
      >
        <div className="grid w-full grid-cols-1 gap-2.5 sm:grid-cols-3 lg:w-auto lg:min-w-[540px]">
          <select
            aria-label="Filter by region"
            value={region}
            onChange={(e) => setRegion(e.target.value)}
            className="h-9 rounded-lg border border-slate-200 bg-white px-3 text-[13px] font-medium text-[#0F172A] shadow-2xs transition-colors hover:border-slate-300 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#2563EB]/30"
          >
            <option value="">All Regions</option>
            {(data?.filter_options.regions ?? []).map((opt) => (
              <option key={opt} value={opt}>
                {opt}
              </option>
            ))}
          </select>

          <select
            aria-label="Filter by route to market"
            value={routeToMarket}
            onChange={(e) => setRouteToMarket(e.target.value)}
            className="h-9 rounded-lg border border-slate-200 bg-white px-3 text-[13px] font-medium text-[#0F172A] shadow-2xs transition-colors hover:border-slate-300 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#2563EB]/30"
          >
            <option value="">All Channels</option>
            {(data?.filter_options.route_to_markets ?? []).map((opt) => (
              <option key={opt} value={opt}>
                {opt}
              </option>
            ))}
          </select>

          <select
            aria-label="Filter by risk tier"
            value={riskTier}
            onChange={(e) => setRiskTier(e.target.value)}
            className="h-9 rounded-lg border border-slate-200 bg-white px-3 text-[13px] font-medium text-[#0F172A] shadow-2xs transition-colors hover:border-slate-300 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#2563EB]/30"
          >
            <option value="">All Risk Tiers</option>
            {(data?.filter_options.risk_tiers ?? ["Healthy", "Watchlist", "High Risk"]).map(
              (opt) => (
                <option key={opt} value={opt}>
                  {opt}
                </option>
              ),
            )}
          </select>
        </div>

        <div className="flex items-center gap-3">
          {kpis && (
            <span className="text-xs font-medium text-[#64748B] num-mono">
              {kpis.open_deal_count} deals | {formatUsd(kpis.total_open_pipeline_usd)} pipeline
            </span>
          )}
          {hasActiveFilters && (
            <button
              type="button"
              onClick={handleResetFilters}
              className="inline-flex h-9 items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3 text-xs font-medium text-[#475569] transition-colors hover:bg-slate-50 hover:text-[#0F172A] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#2563EB]/30"
            >
              <RotateCcw className="h-3.5 w-3.5" />
              <span>Reset</span>
            </button>
          )}
        </div>
      </section>

      {error && (
        <div
          role="alert"
          className="rounded-xl border border-red-200 bg-[#FEF2F2] px-4 py-3 text-sm text-[#DC2626]"
        >
          {error}
        </div>
      )}

      {/* Architectural Metric Ribbon: One unified hairline-divided surface */}
      {loading && !data ? (
        <KpiGridSkeleton />
      ) : kpis ? (
        <section
          aria-label="Key performance indicators"
          className="surface-card grid grid-cols-1 divide-y divide-slate-200/80 overflow-hidden rounded-2xl sm:grid-cols-2 sm:divide-y-0 sm:divide-x xl:grid-cols-4"
        >
          {/* 1. CRM Weighted */}
          <div className="flex flex-col justify-between p-6">
            <div className="text-[13px] font-medium text-[#64748B]">CRM Weighted Forecast</div>
            <div className="mt-3 text-[28px] leading-none font-bold tracking-[-0.03em] text-[#0F172A] num-mono">
              {formatUsd(kpis.crm_weighted_forecast_usd)}
            </div>
            <div className="mt-3 text-xs text-[#64748B] num-mono">
              Avg deal {formatUsd(kpis.average_deal_size_usd)}
            </div>
          </div>

          {/* 2. ML Calibrated (Primary Focal Metric) */}
          <div className="flex flex-col justify-between bg-indigo-50/25 p-6">
            <div className="flex items-center justify-between gap-2">
              <span className="text-[13px] font-medium text-[#4F46E5]">ML Calibrated Forecast</span>
              <span
                className={`inline-flex items-center gap-0.5 rounded-md px-1.5 py-0.5 text-xs font-semibold num-mono ${
                  gapIsPositive
                    ? "bg-[#ECFDF5] text-[#059669]"
                    : "bg-[#FEF2F2] text-[#DC2626]"
                }`}
              >
                {gapIsPositive ? (
                  <TrendingUp className="h-3 w-3" />
                ) : (
                  <TrendingDown className="h-3 w-3" />
                )}
                {formatSignedPctPoints(kpis.forecast_gap_pct)}
              </span>
            </div>
            <div className="mt-3 text-[28px] leading-none font-bold tracking-[-0.03em] text-[#4F46E5] num-mono">
              {formatUsd(kpis.ml_calibrated_forecast_usd)}
            </div>
            <div className="mt-3 text-xs text-[#64748B] num-mono">
              Gap{" "}
              <span
                className={`font-semibold ${
                  gapIsPositive ? "text-[#059669]" : "text-[#DC2626]"
                }`}
              >
                {formatSignedUsd(kpis.forecast_gap_usd)}
              </span>{" "}
              vs CRM
            </div>
          </div>

          {/* 3. Revenue at Risk */}
          <div className="flex flex-col justify-between p-6">
            <div className="flex items-center justify-between gap-2">
              <span className="text-[13px] font-medium text-[#64748B]">Revenue at Risk</span>
              <span className="text-xs font-semibold text-[#DC2626] num-mono">
                {riskSharePct.toFixed(0)}% share
              </span>
            </div>
            <div className="mt-3 text-[28px] leading-none font-bold tracking-[-0.03em] text-[#DC2626] num-mono">
              {formatUsd(kpis.revenue_at_risk_usd)}
            </div>
            <div className="mt-3 space-y-1.5">
              <div className="h-1.5 w-full overflow-hidden rounded-full bg-slate-100">
                <div
                  className="h-full rounded-full bg-[#DC2626] transition-all duration-300"
                  style={{ width: `${Math.min(100, riskSharePct)}%` }}
                />
              </div>
              <div className="text-xs text-[#64748B] num-mono">
                {kpis.high_risk_deal_count} High Risk deals
              </div>
            </div>
          </div>

          {/* 4. Sales Velocity */}
          <div className="flex flex-col justify-between p-6">
            <div className="text-[13px] font-medium text-[#64748B]">Sales Velocity</div>
            <div className="mt-3 text-[28px] leading-none font-bold tracking-[-0.03em] text-[#0F172A] num-mono">
              {formatUsd(kpis.sales_velocity_usd_per_day)}
              <span className="ml-0.5 text-sm font-medium text-[#94A3B8]">/day</span>
            </div>
            <div className="mt-3 text-xs text-[#64748B] num-mono">
              {kpis.median_sales_cycle_days.toFixed(0)}d cycle | {formatPct(kpis.predicted_win_rate)} win
            </div>
          </div>
        </section>
      ) : null}

      {/* Unified Analytics Split Surface: Forecast by Stage (8) | Risk Composition (4) */}
      {loading && !data ? (
        <OverviewChartsSkeleton />
      ) : data ? (
        <section className="surface-card grid grid-cols-1 divide-y divide-slate-200/80 overflow-hidden rounded-2xl xl:grid-cols-12 xl:divide-x xl:divide-y-0">
          {/* Left 8 cols: Forecast by Stage (Interactive Cross-Filter) */}
          <div className="flex flex-col p-6 xl:col-span-8">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div className="flex items-center gap-2.5">
                <h2 className="text-[15px] font-semibold tracking-[-0.01em] text-[#0F172A]">
                  Forecast by Stage
                </h2>
                {selectedStage && (
                  <button
                    type="button"
                    onClick={() => setSelectedStage("")}
                    className="rounded-md bg-indigo-50 px-2 py-0.5 text-xs font-medium text-[#4F46E5] ring-1 ring-inset ring-indigo-200/80 hover:bg-indigo-100"
                  >
                    {selectedStage} x
                  </button>
                )}
              </div>
              <div className="flex items-center gap-5 text-xs font-medium text-[#475569]">
                <span className="inline-flex items-center gap-2">
                  <span className="h-2.5 w-2.5 rounded-xs bg-[#CBD5E1]" />
                  CRM Weighted
                </span>
                <span className="inline-flex items-center gap-2">
                  <span className="h-2.5 w-2.5 rounded-xs bg-[#4F46E5]" />
                  ML Calibrated
                </span>
              </div>
            </div>

            <div className="mt-5 h-[270px] w-full">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart
                  data={data.stage_breakdown}
                  margin={{ top: 8, right: 8, left: 0, bottom: 0 }}
                  barGap={8}
                >
                  <CartesianGrid strokeDasharray="2 4" vertical={false} stroke="#E2E8F0" />
                  <XAxis
                    dataKey="stage"
                    tick={{ fill: "#475569", fontSize: 12, fontWeight: 500 }}
                    axisLine={{ stroke: "#E2E8F0" }}
                    tickLine={false}
                  />
                  <YAxis
                    tickFormatter={(v: number) => formatAxisUsd(v)}
                    tick={{ fill: "#64748B", fontSize: 12, fontFamily: "JetBrains Mono, monospace" }}
                    axisLine={false}
                    tickLine={false}
                    width={64}
                  />
                  <Tooltip content={<StageForecastTooltip />} cursor={{ fill: "#F8FAFC" }} />
                  <Bar
                    dataKey="crm_weighted_usd"
                    name="CRM Weighted"
                    radius={[5, 5, 0, 0]}
                    maxBarSize={44}
                    className="cursor-pointer"
                    onClick={(barData) => {
                      if (barData?.stage) {
                        toggleStageFilter(String(barData.stage));
                      }
                    }}
                  >
                    {data.stage_breakdown.map((entry) => (
                      <Cell
                        key={`crm-${entry.stage}`}
                        fill="#CBD5E1"
                        fillOpacity={
                          selectedStage && selectedStage !== entry.stage ? 0.35 : 1
                        }
                      />
                    ))}
                  </Bar>
                  <Bar
                    dataKey="ml_calibrated_usd"
                    name="ML Calibrated"
                    radius={[5, 5, 0, 0]}
                    maxBarSize={44}
                    className="cursor-pointer"
                    onClick={(barData) => {
                      if (barData?.stage) {
                        toggleStageFilter(String(barData.stage));
                      }
                    }}
                  >
                    {data.stage_breakdown.map((entry) => (
                      <Cell
                        key={`ml-${entry.stage}`}
                        fill="#4F46E5"
                        fillOpacity={
                          selectedStage && selectedStage !== entry.stage ? 0.3 : 1
                        }
                      />
                    ))}
                  </Bar>
                </BarChart>
              </ResponsiveContainer>
            </div>

            {/* Interactive Stage Quick Pills (keyboard accessible alternative to bar click) */}
            <div className="mt-4 flex flex-wrap items-center gap-2 border-t border-slate-100 pt-3.5">
              {data.stage_breakdown.map((item) => {
                const isSelected = selectedStage === item.stage;
                return (
                  <button
                    key={item.stage}
                    type="button"
                    onClick={() => toggleStageFilter(item.stage)}
                    className={`inline-flex items-center gap-2 rounded-lg px-2.5 py-1 text-xs font-medium ring-1 ring-inset transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#2563EB]/30 ${
                      isSelected
                        ? "bg-indigo-50 text-[#4F46E5] ring-indigo-300"
                        : "bg-[#F8FAFC] text-[#475569] ring-slate-200/80 hover:bg-slate-100 hover:text-[#0F172A]"
                    }`}
                  >
                    <span>{item.stage}</span>
                    <span className="num-mono text-[#64748B]">{item.deal_count}</span>
                  </button>
                );
              })}
            </div>
          </div>

          {/* Right 4 cols: Interactive Risk Composition */}
          <div className="flex flex-col justify-between p-6 xl:col-span-4">
            <div>
              <div className="flex items-center justify-between gap-2">
                <h2 className="text-[15px] font-semibold tracking-[-0.01em] text-[#0F172A]">
                  Risk Composition
                </h2>
                {riskTier && (
                  <button
                    type="button"
                    onClick={() => setRiskTier("")}
                    className="text-xs font-medium text-[#2563EB] hover:underline"
                  >
                    Clear
                  </button>
                )}
              </div>

              {/* Proportional Segmented Bar */}
              <div className="mt-5 flex h-3.5 w-full overflow-hidden rounded-full bg-slate-100">
                {data.risk_distribution.map((tier) => (
                  <div
                    key={tier.risk_tier}
                    style={{ width: `${Math.max(tier.pct_of_pipeline, 0)}%` }}
                    className={`h-full transition-all duration-300 ${
                      RISK_BAR_COLORS[tier.risk_tier] ?? "bg-[#4F46E5]"
                    }`}
                    title={`${tier.risk_tier}: ${tier.pct_of_pipeline.toFixed(1)}%`}
                  />
                ))}
              </div>

              {/* Interactive Tier Breakdown Rows */}
              <div className="mt-6 space-y-2.5">
                {data.risk_distribution.map((tier) => {
                  const isSelected = riskTier === tier.risk_tier;
                  return (
                    <button
                      key={tier.risk_tier}
                      type="button"
                      onClick={() =>
                        setRiskTier((prev) => (prev === tier.risk_tier ? "" : tier.risk_tier))
                      }
                      className={[
                        "flex w-full items-center justify-between rounded-xl border px-3.5 py-3 text-left transition-colors",
                        "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#2563EB]/30",
                        isSelected
                          ? "border-[#2563EB] bg-blue-50/40"
                          : "border-slate-200/80 bg-[#F8FAFC]/70 hover:border-slate-300 hover:bg-slate-50",
                      ].join(" ")}
                    >
                      <div className="flex items-center gap-3">
                        <RiskBadge tier={tier.risk_tier} />
                        <span className="text-xs font-medium text-[#64748B] num-mono">
                          {tier.deal_count} deals
                        </span>
                      </div>

                      <div className="text-right num-mono">
                        <div className="text-sm font-semibold text-[#0F172A]">
                          {formatUsd(tier.amount_usd)}
                        </div>
                        <div className="text-xs text-[#64748B]">
                          {tier.pct_of_pipeline.toFixed(1)}%
                        </div>
                      </div>
                    </button>
                  );
                })}
              </div>
            </div>

            <div className="mt-5 flex items-center justify-between border-t border-slate-100 pt-3.5 text-xs text-[#64748B]">
              <span>Total Open Pipeline</span>
              <span className="font-semibold text-[#0F172A] num-mono">
                {formatUsd(data.kpis.total_open_pipeline_usd)}
              </span>
            </div>
          </div>
        </section>
      ) : null}

      {/* Priority Deals Table */}
      {loading && !data ? (
        <TableSkeleton rows={6} />
      ) : data ? (
        <section className="surface-card overflow-hidden rounded-2xl">
          <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-200/80 px-6 py-4">
            <div className="flex items-center gap-2.5">
              <h2 className="text-[15px] font-semibold tracking-[-0.01em] text-[#0F172A]">
                Priority Deals
              </h2>
              {selectedStage && (
                <span className="rounded-md bg-indigo-50 px-2 py-0.5 text-xs font-medium text-[#4F46E5] ring-1 ring-inset ring-indigo-200/80">
                  {selectedStage}
                </span>
              )}
            </div>

            <div className="flex items-center gap-2">
              <div className="flex items-center gap-1" role="group" aria-label="Scroll table horizontally">
                <button
                  type="button"
                  onClick={() => slideTable("left")}
                  disabled={!canScrollLeft}
                  aria-label="Scroll table left"
                  title="Scroll left"
                  className="inline-flex h-8 w-8 items-center justify-center rounded-lg border border-slate-200 bg-white text-[#475569] transition-colors hover:bg-slate-50 hover:text-[#0F172A] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#2563EB]/30 disabled:cursor-not-allowed disabled:opacity-35"
                >
                  <ChevronLeft className="h-4 w-4" />
                </button>
                <button
                  type="button"
                  onClick={() => slideTable("right")}
                  disabled={!canScrollRight}
                  aria-label="Scroll table right"
                  title="Scroll right"
                  className="inline-flex h-8 w-8 items-center justify-center rounded-lg border border-slate-200 bg-white text-[#475569] transition-colors hover:bg-slate-50 hover:text-[#0F172A] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#2563EB]/30 disabled:cursor-not-allowed disabled:opacity-35"
                >
                  <ChevronRight className="h-4 w-4" />
                </button>
              </div>

              <button
                type="button"
                onClick={() => navigate("/deals?view=table")}
                className="inline-flex h-8 items-center gap-1.5 rounded-lg px-2.5 text-xs font-medium text-[#2563EB] transition-colors hover:bg-blue-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#2563EB]/30"
              >
                <span>View All Deals</span>
                <ArrowRight className="h-3.5 w-3.5" />
              </button>
            </div>
          </div>

          {stageDealsLoading ? (
            <div className="p-6">
              <div className="space-y-3">
                {Array.from({ length: 5 }).map((_, idx) => (
                  <div key={idx} className="h-8 w-full rounded skeleton-shimmer" />
                ))}
              </div>
            </div>
          ) : visiblePriorityDeals.length === 0 ? (
            <div className="flex flex-col items-center justify-center px-6 py-12 text-center">
              <p className="text-sm font-medium text-[#0F172A]">
                No deals match the selected filters.
              </p>
              <button
                type="button"
                onClick={handleResetFilters}
                className="mt-4 inline-flex items-center gap-1.5 rounded-lg bg-[#0F172A] px-4 py-2 text-xs font-medium text-white hover:bg-slate-800 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#2563EB]/30"
              >
                <RotateCcw className="h-3.5 w-3.5" />
                <span>Reset Filters</span>
              </button>
            </div>
          ) : (
            <div
              ref={tableScrollRef}
              onScroll={updateScrollButtons}
              className="table-scroll-x"
            >
              <table className="w-full min-w-[1220px] table-fixed border-collapse text-left text-[13px]">
                <colgroup>
                  <col className="w-[96px]" />
                  <col className="w-[240px]" />
                  <col className="w-[150px]" />
                  <col className="w-[120px]" />
                  <col className="w-[170px]" />
                  <col className="w-[120px]" />
                  <col className="w-[130px]" />
                  <col className="w-[110px]" />
                  <col className="w-[260px]" />
                </colgroup>
                <thead>
                  <tr className="border-b border-slate-200/80 bg-[#F8FAFC] text-xs font-medium text-[#64748B]">
                    <th className="sticky left-0 z-10 bg-[#F8FAFC] px-6 py-3">ID</th>
                    <th className="px-3 py-3">Account</th>
                    <th className="px-3 py-3">Owner</th>
                    <th className="px-3 py-3">Region</th>
                    <th className="px-3 py-3">Stage</th>
                    <th className="px-3 py-3 text-right">Amount</th>
                    <th className="px-3 py-3 text-right">CRM vs ML</th>
                    <th className="px-3 py-3">Risk</th>
                    <th className="px-6 py-3">Primary Driver</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {visiblePriorityDeals.map((deal) => (
                    <tr
                      key={deal.deal_id}
                      tabIndex={0}
                      onClick={() => navigate(`/deals/${deal.deal_id}`)}
                      onKeyDown={(e) => {
                        if (e.key === "Enter" || e.key === " ") {
                          e.preventDefault();
                          navigate(`/deals/${deal.deal_id}`);
                        }
                      }}
                      className="group cursor-pointer align-middle transition-colors hover:bg-slate-50/90 focus-visible:bg-blue-50/50 focus-visible:outline-none"
                    >
                      <td className="sticky left-0 z-10 whitespace-nowrap bg-white px-6 py-3.5 text-xs font-semibold text-[#2563EB] num-mono transition-colors group-hover:bg-slate-50">
                        {deal.deal_id}
                      </td>
                      <td className="px-3 py-3.5" title={deal.company_name}>
                        <div className="truncate font-medium text-[#0F172A] group-hover:text-[#2563EB]">
                          {deal.company_name}
                        </div>
                      </td>
                      <td className="px-3 py-3.5" title={deal.owner_name}>
                        <div className="truncate text-[#475569]">{deal.owner_name}</div>
                      </td>
                      <td className="px-3 py-3.5">
                        <div className="truncate text-[#475569]">{deal.region}</div>
                      </td>
                      <td className="px-3 py-3.5" title={deal.crm_stage}>
                        <div className="truncate text-[#475569]">{deal.crm_stage}</div>
                      </td>
                      <td className="whitespace-nowrap px-3 py-3.5 text-right font-semibold text-[#0F172A] num-mono">
                        {formatUsd(deal.amount_usd)}
                      </td>
                      <td className="whitespace-nowrap px-3 py-3.5 text-right text-xs num-mono">
                        <span className="text-[#94A3B8]">{formatPct(deal.crm_stage_weight, 0)}</span>
                        <span className="mx-1.5 text-slate-300">-&gt;</span>
                        <span
                          className={`font-semibold ${
                            deal.ml_win_probability < 0.35
                              ? "text-[#DC2626]"
                              : deal.ml_win_probability < 0.65
                                ? "text-[#D97706]"
                                : "text-[#059669]"
                          }`}
                        >
                          {formatPct(deal.ml_win_probability)}
                        </span>
                      </td>
                      <td className="whitespace-nowrap px-3 py-3.5">
                        <RiskBadge tier={deal.risk_tier} />
                      </td>
                      <td className="px-6 py-3.5" title={deal.top_risk_driver}>
                        <div className="truncate text-xs text-[#64748B]">
                          {deal.top_risk_driver}
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>
      ) : null}
    </div>
  );
}
