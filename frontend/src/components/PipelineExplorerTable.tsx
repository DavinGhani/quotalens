import { useCallback, useEffect, useRef, useState } from "react";
import { ChevronLeft, ChevronRight, RotateCcw, Search } from "lucide-react";

import { fetchDeals } from "../lib/api";
import { formatPct, formatUsd } from "../lib/formatters";
import type { DealsListResponse } from "../types/api";
import { RiskBadge } from "./RiskBadge";
import { TableSkeleton } from "./Skeletons";

interface PipelineExplorerTableProps {
  activeDealId?: string;
  onSelectDeal: (dealId: string) => void;
}

const REGIONS = [
  "Mid-Atlantic",
  "Midwest",
  "Northeast",
  "Northwest",
  "Pacific",
  "Southeast",
  "Southwest",
] as const;

const STAGES = ["Discovery", "Validation", "Qualification/Proposal"] as const;

const SORT_OPTIONS = [
  { label: "Sort: Revenue at Risk", value: "revenue_at_risk_desc" },
  { label: "Sort: Highest Risk", value: "risk_desc" },
  { label: "Sort: Highest Win Prob", value: "risk_asc" },
  { label: "Sort: Largest Deal", value: "amount_desc" },
  { label: "Sort: Longest in Stage", value: "elapsed_desc" },
  { label: "Sort: Soonest Close", value: "close_date_asc" },
] as const;

export function PipelineExplorerTable({
  activeDealId,
  onSelectDeal,
}: PipelineExplorerTableProps) {
  const [search, setSearch] = useState("");
  const [region, setRegion] = useState("");
  const [riskTier, setRiskTier] = useState("");
  const [stage, setStage] = useState("");
  const [sortBy, setSortBy] = useState("revenue_at_risk_desc");
  const [page, setPage] = useState(1);
  const limit = 20;

  const [response, setResponse] = useState<DealsListResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const scrollRef = useRef<HTMLDivElement | null>(null);
  const [canScrollLeft, setCanScrollLeft] = useState(false);
  const [canScrollRight, setCanScrollRight] = useState(false);

  const updateScrollButtons = useCallback(() => {
    const el = scrollRef.current;
    if (!el) {
      setCanScrollLeft(false);
      setCanScrollRight(false);
      return;
    }
    setCanScrollLeft(el.scrollLeft > 4);
    setCanScrollRight(el.scrollLeft + el.clientWidth < el.scrollWidth - 4);
  }, []);

  const slideTable = (dir: "left" | "right") => {
    scrollRef.current?.scrollBy({ left: dir === "right" ? 320 : -320, behavior: "smooth" });
  };

  useEffect(() => {
    setPage(1);
  }, [search, region, riskTier, stage, sortBy]);

  useEffect(() => {
    let active = true;
    setLoading(true);
    setError(null);

    const timer = window.setTimeout(() => {
      fetchDeals({
        search: search.trim() || undefined,
        region: region || undefined,
        risk_tier: riskTier || undefined,
        crm_stage: stage || undefined,
        sort_by: sortBy,
        page,
        limit,
      })
        .then((res) => {
          if (active) {
            setResponse(res);
            setLoading(false);
          }
        })
        .catch((err: unknown) => {
          if (active) {
            setError(err instanceof Error ? err.message : "Failed to load pipeline deals.");
            setLoading(false);
          }
        });
    }, 120);

    return () => {
      active = false;
      window.clearTimeout(timer);
    };
  }, [search, region, riskTier, stage, sortBy, page]);

  useEffect(() => {
    updateScrollButtons();
    const onResize = () => updateScrollButtons();
    window.addEventListener("resize", onResize);
    return () => window.removeEventListener("resize", onResize);
  }, [response, updateScrollButtons]);

  const hasFilters = Boolean(search || region || riskTier || stage);
  const total = response?.total ?? 0;
  const totalPages = response?.total_pages ?? 1;
  const startRow = total === 0 ? 0 : (page - 1) * limit + 1;
  const endRow = Math.min(page * limit, total);

  const handleReset = () => {
    setSearch("");
    setRegion("");
    setRiskTier("");
    setStage("");
    setSortBy("revenue_at_risk_desc");
    setPage(1);
  };

  return (
    <div className="space-y-4">
      {/* Filter & Sort Controls */}
      <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2 lg:grid-cols-[1.3fr_1fr_1fr_1fr_1.1fr_auto]">
        <div className="relative">
          <Search className="pointer-events-none absolute left-3 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-[#94A3B8]" />
          <input
            type="search"
            aria-label="Search all deals"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search ID, account, owner..."
            className="h-9 w-full rounded-lg border border-slate-200 bg-white pl-8 pr-3 text-[13px] text-[#0F172A] shadow-2xs placeholder:text-[#94A3B8] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#2563EB]/30"
          />
        </div>

        <select
          aria-label="Filter by region"
          value={region}
          onChange={(e) => setRegion(e.target.value)}
          className="h-9 rounded-lg border border-slate-200 bg-white px-3 text-[13px] font-medium text-[#0F172A] shadow-2xs focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#2563EB]/30"
        >
          <option value="">All Regions</option>
          {REGIONS.map((r) => (
            <option key={r} value={r}>
              {r}
            </option>
          ))}
        </select>

        <select
          aria-label="Filter by risk tier"
          value={riskTier}
          onChange={(e) => setRiskTier(e.target.value)}
          className="h-9 rounded-lg border border-slate-200 bg-white px-3 text-[13px] font-medium text-[#0F172A] shadow-2xs focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#2563EB]/30"
        >
          <option value="">All Risk Tiers</option>
          <option value="High Risk">High Risk</option>
          <option value="Watchlist">Watchlist</option>
          <option value="Healthy">Healthy</option>
        </select>

        <select
          aria-label="Filter by stage"
          value={stage}
          onChange={(e) => setStage(e.target.value)}
          className="h-9 rounded-lg border border-slate-200 bg-white px-3 text-[13px] font-medium text-[#0F172A] shadow-2xs focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#2563EB]/30"
        >
          <option value="">All Stages</option>
          {STAGES.map((s) => (
            <option key={s} value={s}>
              {s}
            </option>
          ))}
        </select>

        <select
          aria-label="Sort deals"
          value={sortBy}
          onChange={(e) => setSortBy(e.target.value)}
          className="h-9 rounded-lg border border-slate-200 bg-white px-3 text-[13px] font-medium text-[#0F172A] shadow-2xs focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#2563EB]/30"
        >
          {SORT_OPTIONS.map((opt) => (
            <option key={opt.value} value={opt.value}>
              {opt.label}
            </option>
          ))}
        </select>

        <button
          type="button"
          onClick={handleReset}
          disabled={!hasFilters && sortBy === "revenue_at_risk_desc"}
          className="inline-flex h-9 items-center justify-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3 text-xs font-medium text-[#475569] shadow-2xs hover:bg-slate-50 hover:text-[#0F172A] disabled:cursor-not-allowed disabled:opacity-40"
        >
          <RotateCcw className="h-3.5 w-3.5" />
          <span>Reset</span>
        </button>
      </div>

      {error && (
        <div
          role="alert"
          className="rounded-xl border border-red-200 bg-[#FEF2F2] px-4 py-3 text-sm text-[#DC2626]"
        >
          {error}
        </div>
      )}

      {loading && !response ? (
        <TableSkeleton rows={8} />
      ) : (
        <section className="surface-card overflow-hidden rounded-2xl">
          <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-200/80 px-6 py-4">
            <div className="flex items-center gap-2.5">
              <h2 className="text-[15px] font-semibold tracking-[-0.01em] text-[#0F172A]">
                All Pipeline Deals
              </h2>
              <span className="rounded-md bg-slate-100 px-2 py-0.5 text-xs font-medium text-[#475569] num-mono">
                {total} deals
              </span>
            </div>

            <div className="flex items-center gap-1" role="group" aria-label="Scroll table horizontally">
              <button
                type="button"
                onClick={() => slideTable("left")}
                disabled={!canScrollLeft}
                aria-label="Scroll table left"
                className="inline-flex h-8 w-8 items-center justify-center rounded-lg border border-slate-200 bg-white text-[#475569] hover:bg-slate-50 hover:text-[#0F172A] disabled:cursor-not-allowed disabled:opacity-35"
              >
                <ChevronLeft className="h-4 w-4" />
              </button>
              <button
                type="button"
                onClick={() => slideTable("right")}
                disabled={!canScrollRight}
                aria-label="Scroll table right"
                className="inline-flex h-8 w-8 items-center justify-center rounded-lg border border-slate-200 bg-white text-[#475569] hover:bg-slate-50 hover:text-[#0F172A] disabled:cursor-not-allowed disabled:opacity-35"
              >
                <ChevronRight className="h-4 w-4" />
              </button>
            </div>
          </div>

          {!response || response.items.length === 0 ? (
            <div className="flex flex-col items-center justify-center px-6 py-12 text-center">
              <p className="text-sm font-medium text-[#0F172A]">
                No deals match the current search or filters.
              </p>
              <button
                type="button"
                onClick={handleReset}
                className="mt-4 rounded-lg bg-[#0F172A] px-4 py-2 text-xs font-medium text-white hover:bg-slate-800"
              >
                Reset Filters
              </button>
            </div>
          ) : (
            <>
              <div
                ref={scrollRef}
                onScroll={updateScrollButtons}
                className="table-scroll-x"
              >
                <table className="w-full min-w-[1260px] table-fixed border-collapse text-left text-[13px]">
                  <colgroup>
                    <col className="w-[96px]" />
                    <col className="w-[240px]" />
                    <col className="w-[140px]" />
                    <col className="w-[115px]" />
                    <col className="w-[165px]" />
                    <col className="w-[92px]" />
                    <col className="w-[116px]" />
                    <col className="w-[130px]" />
                    <col className="w-[106px]" />
                    <col className="w-[250px]" />
                  </colgroup>
                  <thead>
                    <tr className="border-b border-slate-200/80 bg-[#F8FAFC] text-xs font-medium text-[#64748B]">
                      <th className="sticky left-0 z-10 bg-[#F8FAFC] px-6 py-3">ID</th>
                      <th className="px-3 py-3">Account</th>
                      <th className="px-3 py-3">Owner</th>
                      <th className="px-3 py-3">Region</th>
                      <th className="px-3 py-3">Stage</th>
                      <th className="px-3 py-3 text-right">Days</th>
                      <th className="px-3 py-3 text-right">Amount</th>
                      <th className="px-3 py-3 text-right">CRM vs ML</th>
                      <th className="px-3 py-3">Risk</th>
                      <th className="px-6 py-3">Primary Driver</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {response.items.map((deal) => {
                      const isCurrent = deal.deal_id === activeDealId;
                      return (
                        <tr
                          key={deal.deal_id}
                          tabIndex={0}
                          onClick={() => onSelectDeal(deal.deal_id)}
                          onKeyDown={(e) => {
                            if (e.key === "Enter" || e.key === " ") {
                              e.preventDefault();
                              onSelectDeal(deal.deal_id);
                            }
                          }}
                          className={`group cursor-pointer align-middle transition-colors focus-visible:outline-none ${
                            isCurrent ? "bg-blue-50/50" : "hover:bg-slate-50/90"
                          }`}
                        >
                          <td
                            className={`sticky left-0 z-10 whitespace-nowrap px-6 py-3.5 text-xs font-semibold text-[#2563EB] num-mono transition-colors ${
                              isCurrent ? "bg-blue-50/50" : "bg-white group-hover:bg-slate-50"
                            }`}
                          >
                            {deal.deal_id}
                          </td>
                          <td className="px-3 py-3.5" title={deal.company_name}>
                            <div className="truncate font-medium text-[#0F172A] group-hover:text-[#2563EB]">
                              {deal.company_name}
                            </div>
                          </td>
                          <td className="px-3 py-3.5">
                            <div className="truncate text-[#475569]">{deal.owner_name}</div>
                          </td>
                          <td className="px-3 py-3.5">
                            <div className="truncate text-[#475569]">{deal.region}</div>
                          </td>
                          <td className="px-3 py-3.5">
                            <div className="truncate text-[#475569]">{deal.crm_stage}</div>
                          </td>
                          <td className="whitespace-nowrap px-3 py-3.5 text-right text-xs text-[#64748B] num-mono">
                            {deal.elapsed_days_in_sales_stage}d
                          </td>
                          <td className="whitespace-nowrap px-3 py-3.5 text-right font-semibold text-[#0F172A] num-mono">
                            {formatUsd(deal.amount_usd)}
                          </td>
                          <td className="whitespace-nowrap px-3 py-3.5 text-right text-xs num-mono">
                            <span className="text-[#94A3B8]">
                              {formatPct(deal.crm_stage_weight, 0)}
                            </span>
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
                      );
                    })}
                  </tbody>
                </table>
              </div>

              {/* Pagination Footer */}
              <div className="flex flex-wrap items-center justify-between gap-3 border-t border-slate-200/80 bg-[#F8FAFC] px-6 py-3 text-xs">
                <span className="text-[#64748B] num-mono">
                  Showing {startRow}-{endRow} of {total} deals
                </span>
                <div className="flex items-center gap-2">
                  <button
                    type="button"
                    disabled={page <= 1}
                    onClick={() => setPage((p) => Math.max(1, p - 1))}
                    className="inline-flex h-8 items-center gap-1 rounded-lg border border-slate-200 bg-white px-2.5 font-medium text-[#0F172A] hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-40"
                  >
                    <ChevronLeft className="h-3.5 w-3.5" />
                    <span>Prev</span>
                  </button>
                  <span className="px-2 font-medium text-[#475569] num-mono">
                    Page {page} of {Math.max(1, totalPages)}
                  </span>
                  <button
                    type="button"
                    disabled={page >= totalPages}
                    onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
                    className="inline-flex h-8 items-center gap-1 rounded-lg border border-slate-200 bg-white px-2.5 font-medium text-[#0F172A] hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-40"
                  >
                    <span>Next</span>
                    <ChevronRight className="h-3.5 w-3.5" />
                  </button>
                </div>
              </div>
            </>
          )}
        </section>
      )}
    </div>
  );
}
