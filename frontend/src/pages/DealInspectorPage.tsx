import { useCallback, useEffect, useState } from "react";
import { useNavigate, useParams, useSearchParams } from "react-router-dom";
import { ChevronLeft, ChevronRight, List, Search, SlidersHorizontal } from "lucide-react";

import { CrmActionsCard } from "../components/CrmActionsCard";
import { PipelineExplorerTable } from "../components/PipelineExplorerTable";
import { RescuePlaybookCard } from "../components/RescuePlaybookCard";
import { RiskBadge } from "../components/RiskBadge";
import { ShapDivergingChart } from "../components/ShapDivergingChart";
import { DealInspectorSkeleton } from "../components/Skeletons";
import { WhatIfSimulator } from "../components/WhatIfSimulator";
import { fetchDealDetail, fetchDeals } from "../lib/api";
import { formatDateShort, formatPct, formatUsd } from "../lib/formatters";
import type { DealDetailResponse, DealSummary, SimulateResponse } from "../types/api";

export function DealInspectorPage() {
  const { dealId } = useParams<{ dealId?: string }>();
  const [searchParams, setSearchParams] = useSearchParams();
  const navigate = useNavigate();

  const initialView = searchParams.get("view") === "table" ? "table" : "inspector";
  const [viewMode, setViewMode] = useState<"inspector" | "table">(initialView);

  const [dealList, setDealList] = useState<DealSummary[]>([]);
  const [totalDeals, setTotalDeals] = useState<number>(200);
  const [searchTerm, setSearchTerm] = useState("");
  const [listRiskFilter, setListRiskFilter] = useState("");
  const [deal, setDeal] = useState<DealDetailResponse | null>(null);
  const [liveSim, setLiveSim] = useState<SimulateResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const handleSimulationChange = useCallback((result: SimulateResponse | null) => {
    setLiveSim(result);
  }, []);

  useEffect(() => {
    const paramView = searchParams.get("view");
    if (paramView === "table") {
      setViewMode("table");
    }
  }, [searchParams]);

  const switchView = (mode: "inspector" | "table") => {
    setViewMode(mode);
    const next = new URLSearchParams(searchParams);
    if (mode === "table") {
      next.set("view", "table");
    } else {
      next.delete("view");
    }
    setSearchParams(next, { replace: true });
  };

  // Load filtered deals and immediately switch to the first matching deal when
  // the current dealId does not belong to the newly selected Risk Tier or search
  useEffect(() => {
    let active = true;
    const timer = window.setTimeout(() => {
      fetchDeals({
        search: searchTerm.trim() || undefined,
        risk_tier: listRiskFilter || undefined,
        sort_by: "revenue_at_risk_desc",
        page: 1,
        limit: 200,
      })
        .then((res) => {
          if (!active) {
            return;
          }
          setDealList(res.items);
          if (!searchTerm.trim() && !listRiskFilter) {
            setTotalDeals(res.total);
          }

          if (res.items.length === 0) {
            if (listRiskFilter || searchTerm.trim()) {
              setDeal(null);
              setLoading(false);
            }
            return;
          }

          const currentStillMatches = Boolean(
            dealId && res.items.some((item) => item.deal_id === dealId),
          );
          if (!currentStillMatches) {
            const targetPath = `/deals/${res.items[0].deal_id}${
              viewMode === "table" ? "?view=table" : ""
            }`;
            navigate(targetPath, { replace: true });
          }
        })
        .catch((err: unknown) => {
          if (active && !dealId) {
            setError(err instanceof Error ? err.message : "Failed to load active deals.");
            setLoading(false);
          }
        });
    }, 100);

    return () => {
      active = false;
      window.clearTimeout(timer);
    };
  }, [dealId, navigate, searchTerm, listRiskFilter, viewMode]);

  useEffect(() => {
    if (!dealId) {
      return;
    }
    let active = true;
    setLoading(true);
    setError(null);
    setLiveSim(null);

    fetchDealDetail(dealId)
      .then((res) => {
        if (active) {
          setDeal(res);
          setLoading(false);
        }
      })
      .catch((err: unknown) => {
        if (active) {
          setError(err instanceof Error ? err.message : `Failed to load deal ${dealId}.`);
          setDeal(null);
          setLoading(false);
        }
      });

    return () => {
      active = false;
    };
  }, [dealId]);

  const currentIdx = dealList.findIndex((item) => item.deal_id === dealId);
  const prevDealId = currentIdx > 0 ? dealList[currentIdx - 1].deal_id : null;
  const nextDealId =
    currentIdx >= 0 && currentIdx < dealList.length - 1 ? dealList[currentIdx + 1].deal_id : null;

  const handleSelectDealFromTable = (selectedId: string) => {
    setListRiskFilter("");
    setSearchTerm("");
    setViewMode("inspector");
    navigate(`/deals/${selectedId}`);
  };

  return (
    <div className="space-y-6">
      {/* Top Mode Toggle + Inline Quick Deal Selector */}
      <section className="flex flex-col gap-3 lg:flex-row lg:items-center lg:justify-between">
        {/* Segmented View Toggle: Inspector vs All Deals (200) */}
        <div
          className="inline-flex w-fit shrink-0 rounded-lg border border-slate-200 bg-white p-0.5 shadow-2xs"
          role="tablist"
          aria-label="Deal Inspector view mode"
        >
          <button
            type="button"
            role="tab"
            aria-selected={viewMode === "inspector"}
            onClick={() => switchView("inspector")}
            className={`inline-flex h-8 items-center gap-1.5 rounded-md px-3 text-xs font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#2563EB]/30 ${
              viewMode === "inspector"
                ? "bg-[#0F172A] text-white"
                : "text-[#475569] hover:text-[#0F172A]"
            }`}
          >
            <SlidersHorizontal className="h-3.5 w-3.5" />
            <span>Inspector</span>
          </button>

          <button
            type="button"
            role="tab"
            aria-selected={viewMode === "table"}
            onClick={() => switchView("table")}
            className={`inline-flex h-8 items-center gap-1.5 rounded-md px-3 text-xs font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#2563EB]/30 ${
              viewMode === "table"
                ? "bg-[#0F172A] text-white"
                : "text-[#475569] hover:text-[#0F172A]"
            }`}
          >
            <List className="h-3.5 w-3.5" />
            <span>All Deals ({totalDeals})</span>
          </button>
        </div>

        {/* Inline Deal Selector Controls (visible in Inspector mode) */}
        {viewMode === "inspector" && (
          <div className="grid flex-1 grid-cols-1 gap-2.5 md:grid-cols-[200px_148px_1fr_auto]">
            <div className="relative">
              <Search className="pointer-events-none absolute left-3 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-[#94A3B8]" />
              <input
                type="search"
                aria-label="Search deals"
                value={searchTerm}
                onChange={(e) => setSearchTerm(e.target.value)}
                placeholder="Search deal or owner..."
                className="h-9 w-full rounded-lg border border-slate-200 bg-white pl-8 pr-3 text-[13px] text-[#0F172A] shadow-2xs placeholder:text-[#94A3B8] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#2563EB]/30"
              />
            </div>

            <select
              aria-label="Filter by risk tier"
              value={listRiskFilter}
              onChange={(e) => setListRiskFilter(e.target.value)}
              className="h-9 rounded-lg border border-slate-200 bg-white px-3 text-[13px] font-medium text-[#0F172A] shadow-2xs focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#2563EB]/30"
            >
              <option value="">All Risk Tiers</option>
              <option value="High Risk">High Risk</option>
              <option value="Watchlist">Watchlist</option>
              <option value="Healthy">Healthy</option>
            </select>

            <select
              aria-label="Choose active deal"
              value={dealId ?? ""}
              onChange={(e) => {
                if (e.target.value) {
                  navigate(`/deals/${e.target.value}`);
                }
              }}
              className="h-9 rounded-lg border border-slate-200 bg-white px-3 text-[13px] font-medium text-[#0F172A] shadow-2xs focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#2563EB]/30"
            >
              {dealList.length === 0 ? (
                <option value="">No matching deals</option>
              ) : (
                dealList.map((item) => (
                  <option key={item.deal_id} value={item.deal_id}>
                    {item.deal_id} | {item.company_name} ({formatUsd(item.amount_usd)},{" "}
                    {formatPct(item.ml_win_probability)})
                  </option>
                ))
              )}
            </select>

            <div className="flex items-center gap-1.5">
              <button
                type="button"
                disabled={!prevDealId}
                onClick={() => prevDealId && navigate(`/deals/${prevDealId}`)}
                aria-label="Previous deal"
                title="Previous deal"
                className="inline-flex h-9 w-9 items-center justify-center rounded-lg border border-slate-200 bg-white text-[#475569] shadow-2xs transition-colors hover:bg-slate-50 hover:text-[#0F172A] disabled:cursor-not-allowed disabled:opacity-40"
              >
                <ChevronLeft className="h-4 w-4" />
              </button>
              <button
                type="button"
                disabled={!nextDealId}
                onClick={() => nextDealId && navigate(`/deals/${nextDealId}`)}
                aria-label="Next deal"
                title="Next deal"
                className="inline-flex h-9 w-9 items-center justify-center rounded-lg border border-slate-200 bg-white text-[#475569] shadow-2xs transition-colors hover:bg-slate-50 hover:text-[#0F172A] disabled:cursor-not-allowed disabled:opacity-40"
              >
                <ChevronRight className="h-4 w-4" />
              </button>
            </div>
          </div>
        )}
      </section>

      {viewMode === "table" ? (
        <PipelineExplorerTable
          activeDealId={dealId}
          onSelectDeal={handleSelectDealFromTable}
        />
      ) : (
        <>
          {error && (
            <div
              role="alert"
              className="rounded-xl border border-red-200 bg-[#FEF2F2] px-4 py-3 text-sm text-[#DC2626]"
            >
              {error}
            </div>
          )}

          {loading ? (
            <DealInspectorSkeleton />
          ) : !deal ? (
            <div className="surface-card flex flex-col items-center justify-center rounded-2xl px-6 py-14 text-center">
              <p className="text-sm font-medium text-[#0F172A]">
                No deals match the current search or risk tier filter.
              </p>
              <button
                type="button"
                onClick={() => {
                  setSearchTerm("");
                  setListRiskFilter("");
                }}
                className="mt-4 rounded-lg bg-[#0F172A] px-4 py-2 text-xs font-medium text-white hover:bg-slate-800"
              >
                Reset Filter
              </button>
            </div>
          ) : (
            <>
              {/* Hero Deal Strip */}
              <section className="surface-card overflow-hidden rounded-2xl">
                <div className="grid grid-cols-1 divide-y divide-slate-200/80 lg:grid-cols-[1fr_auto] lg:divide-x lg:divide-y-0">
                  <div className="min-w-0 p-6">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="rounded-md bg-slate-100 px-2 py-0.5 text-xs font-semibold text-[#0F172A] num-mono">
                        {deal.deal_id}
                      </span>
                      <RiskBadge
                        tier={liveSim ? liveSim.simulated_risk_tier : deal.risk_tier}
                        size="md"
                      />
                      <span className="text-xs font-medium text-[#64748B]">{deal.crm_stage}</span>
                    </div>

                    <h2 className="mt-2.5 truncate text-xl font-semibold tracking-[-0.02em] text-[#0F172A]">
                      {deal.company_name}
                    </h2>

                    <div className="mt-2 flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-[#64748B]">
                      <span>
                        Owner <strong className="font-medium text-[#0F172A]">{deal.owner_name}</strong>
                      </span>
                      <span>
                        Region <strong className="font-medium text-[#0F172A]">{deal.region}</strong>
                      </span>
                      <span>
                        Channel{" "}
                        <strong className="font-medium text-[#0F172A]">{deal.route_to_market}</strong>
                      </span>
                      <span className="num-mono">
                        Close {formatDateShort(deal.expected_close_date)}
                      </span>
                    </div>
                  </div>

                  {/* 3-Metric Hairline Comparison Strip */}
                  <div className="grid grid-cols-3 divide-x divide-slate-200/80">
                    <div className="flex min-w-[132px] flex-col justify-center px-5 py-4 text-right">
                      <div className="text-xs font-medium text-[#64748B]">Amount</div>
                      <div className="mt-1.5 text-xl font-bold tracking-[-0.02em] text-[#0F172A] num-mono">
                        {formatUsd(deal.amount_usd)}
                      </div>
                    </div>

                    <div className="flex min-w-[132px] flex-col justify-center px-5 py-4 text-right">
                      <div className="text-xs font-medium text-[#64748B]">CRM Weight</div>
                      <div className="mt-1.5 text-xl font-bold tracking-[-0.02em] text-[#475569] num-mono">
                        {formatPct(deal.crm_stage_weight, 0)}
                      </div>
                    </div>

                    <div className="flex min-w-[132px] flex-col justify-center bg-indigo-50/35 px-5 py-4 text-right">
                      <div className="text-xs font-medium text-[#4F46E5]">
                        {liveSim ? "Simulated" : "ML Win Prob"}
                      </div>
                      <div className="mt-1.5 text-xl font-bold tracking-[-0.02em] text-[#4F46E5] num-mono">
                        {formatPct(liveSim ? liveSim.simulated_prob : deal.calibrated_probability)}
                      </div>
                    </div>
                  </div>
                </div>
              </section>

              {/* Row 1 Unified Split Surface: SHAP Drivers | What-If Simulator */}
              <section className="surface-card grid grid-cols-1 divide-y divide-slate-200/80 overflow-hidden rounded-2xl xl:grid-cols-2 xl:divide-x xl:divide-y-0">
                <ShapDivergingChart
                  baseProbability={deal.base_probability}
                  calibratedProbability={deal.calibrated_probability}
                  topDrivers={deal.top_shap_drivers}
                  allDrivers={deal.all_shap_drivers}
                  simulation={liveSim}
                />
                <WhatIfSimulator deal={deal} onSimulationChange={handleSimulationChange} />
              </section>

              {/* Row 2 Unified Split Surface: AI Rescue Playbook | Closed-Loop CRM Actions */}
              <section className="surface-card grid grid-cols-1 divide-y divide-slate-200/80 overflow-hidden rounded-2xl xl:grid-cols-2 xl:divide-x xl:divide-y-0">
                <RescuePlaybookCard dealId={deal.deal_id} />
                <CrmActionsCard dealId={deal.deal_id} />
              </section>
            </>
          )}
        </>
      )}
    </div>
  );
}
