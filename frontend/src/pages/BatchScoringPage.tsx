import { useRef, useState } from "react";
import type { ChangeEvent, DragEvent } from "react";
import {
  Database,
  Download,
  TrendingDown,
  TrendingUp,
  Upload,
} from "lucide-react";

import { RiskBadge } from "../components/RiskBadge";
import { TableSkeleton } from "../components/Skeletons";
import { scoreBatchCsv } from "../lib/api";
import {
  downloadTextFile,
  formatPct,
  formatSignedPctPoints,
  formatSignedUsd,
  formatUsd,
} from "../lib/formatters";
import type { BatchScoreResponse } from "../types/api";

const TEMPLATE_CSV = [
  "Opportunity Number,Region,Route To Market,Competitor Type,Supplies Group,Supplies Subgroup,Opportunity Amount USD,Elapsed Days In Sales Stage,Sales Stage Change Count,Total Days Identified Through Closing,Ratio Days Identified To Total Days,Ratio Days Validated To Total Days,Ratio Days Qualified To Total Days,Client Size By Revenue,Client Size By Employee Count,Revenue From Client Past Two Years",
  "900001,Midwest,Reseller,None,Car Accessories,Exterior Accessories,45000,14,2,10,0.0,0.2,0.8,3,3,2",
  "900002,Pacific,Fields Sales,Known,Performance & Non-auto,Shelters & RV,150000,72,5,45,0.6,0.4,0.0,1,1,0",
].join("\n");

export function BatchScoringPage() {
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const [isDragging, setIsDragging] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<BatchScoreResponse | null>(null);

  const runScoring = async (options: { file?: File; useSample?: boolean }) => {
    setLoading(true);
    setError(null);
    try {
      const res = await scoreBatchCsv(options);
      setResult(res);
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Batch scoring failed.");
    } finally {
      setLoading(false);
    }
  };

  const handleFileSelected = (file: File | undefined) => {
    if (!file) {
      return;
    }
    if (!file.name.toLowerCase().endsWith(".csv")) {
      setError("Please upload a valid .csv file.");
      return;
    }
    void runScoring({ file });
  };

  const handleInputChange = (e: ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    handleFileSelected(file);
    e.target.value = "";
  };

  const handleDrop = (e: DragEvent<HTMLDivElement>) => {
    e.preventDefault();
    setIsDragging(false);
    const file = e.dataTransfer.files?.[0];
    handleFileSelected(file);
  };

  const handleDownloadTemplate = () => {
    downloadTextFile("quotalens_batch_template.csv", `${TEMPLATE_CSV}\n`);
  };

  const handleExportForecast = () => {
    if (!result) {
      return;
    }
    downloadTextFile(`quotalens_forecast_${result.batch_id}.csv`, result.csv_export);
  };

  const summary = result?.summary;
  const gapPositive = (summary?.forecast_gap_usd ?? 0) >= 0;

  return (
    <div className="space-y-6">
      {/* Upload Surface */}
      <section className="surface-card rounded-2xl p-6">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h2 className="text-[15px] font-semibold tracking-[-0.01em] text-[#0F172A]">
            Batch Pipeline Scoring
          </h2>
          <div className="flex flex-wrap items-center gap-2.5">
            <button
              type="button"
              onClick={handleDownloadTemplate}
              className="inline-flex h-9 items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3 text-xs font-medium text-[#0F172A] transition-colors hover:bg-slate-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#2563EB]/30"
            >
              <Download className="h-3.5 w-3.5 text-[#475569]" />
              <span>Template CSV</span>
            </button>
            <button
              type="button"
              onClick={() => void runScoring({ useSample: true })}
              disabled={loading}
              className="inline-flex h-9 items-center gap-1.5 rounded-lg bg-[#0F172A] px-3.5 text-xs font-semibold text-white transition-colors hover:bg-slate-800 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#2563EB]/30 disabled:opacity-50"
            >
              <Database className="h-3.5 w-3.5" />
              <span>{loading ? "Scoring..." : "Load Sample Batch (50 Deals)"}</span>
            </button>
          </div>
        </div>

        <div
          role="button"
          tabIndex={0}
          onClick={() => fileInputRef.current?.click()}
          onKeyDown={(e) => {
            if (e.key === "Enter" || e.key === " ") {
              e.preventDefault();
              fileInputRef.current?.click();
            }
          }}
          onDragOver={(e) => {
            e.preventDefault();
            setIsDragging(true);
          }}
          onDragLeave={() => setIsDragging(false)}
          onDrop={handleDrop}
          className={`mt-5 flex cursor-pointer flex-col items-center justify-center rounded-xl border border-dashed px-6 py-9 text-center transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#2563EB]/30 ${
            isDragging
              ? "border-[#2563EB] bg-blue-50/60"
              : "border-slate-300 bg-[#F8FAFC] hover:border-slate-400 hover:bg-slate-100/60"
          }`}
        >
          <input
            ref={fileInputRef}
            type="file"
            accept=".csv,text/csv"
            onChange={handleInputChange}
            className="hidden"
          />
          <div className="flex h-10 w-10 items-center justify-center rounded-lg bg-white text-[#2563EB] ring-1 ring-slate-200">
            <Upload className="h-4 w-4" />
          </div>
          <p className="mt-3 text-sm font-medium text-[#0F172A]">
            Drop a CSV file here or click to browse (max 500 rows)
          </p>
        </div>

        {error && (
          <div
            role="alert"
            className="mt-4 rounded-lg border border-red-200 bg-[#FEF2F2] px-4 py-3 text-xs font-medium text-[#DC2626]"
          >
            {error}
          </div>
        )}
      </section>

      {loading && (
        <div className="space-y-6">
          <div className="surface-card grid grid-cols-1 divide-y divide-slate-200/80 overflow-hidden rounded-2xl md:grid-cols-3 md:divide-x md:divide-y-0">
            {Array.from({ length: 3 }).map((_, i) => (
              <div key={i} className="p-6">
                <div className="h-3.5 w-28 rounded skeleton-shimmer" />
                <div className="mt-3 h-7 w-40 rounded skeleton-shimmer" />
                <div className="mt-2 h-3 w-36 rounded skeleton-shimmer" />
              </div>
            ))}
          </div>
          <TableSkeleton rows={6} />
        </div>
      )}

      {!loading && result && summary && (
        <>
          {/* Unified 3-Column Summary Ribbon */}
          <section
            aria-label="Batch summary"
            className="surface-card grid grid-cols-1 divide-y divide-slate-200/80 overflow-hidden rounded-2xl md:grid-cols-3 md:divide-x md:divide-y-0"
          >
            <div className="flex flex-col justify-between p-6">
              <div className="text-[13px] font-medium text-[#64748B]">Rows Scored</div>
              <div className="mt-3 text-[28px] leading-none font-bold tracking-[-0.03em] text-[#0F172A] num-mono">
                {summary.row_count} deals
              </div>
              <div className="mt-3 text-xs text-[#64748B] num-mono">
                Pipeline {formatUsd(summary.total_pipeline_usd)}
              </div>
            </div>

            <div className="flex flex-col justify-between bg-indigo-50/25 p-6">
              <div className="flex items-center justify-between gap-2">
                <span className="text-[13px] font-medium text-[#4F46E5]">Forecast Gap</span>
                <span
                  className={`inline-flex items-center gap-0.5 rounded-md px-1.5 py-0.5 text-xs font-semibold num-mono ${
                    gapPositive
                      ? "bg-[#ECFDF5] text-[#059669]"
                      : "bg-[#FEF2F2] text-[#DC2626]"
                  }`}
                >
                  {gapPositive ? (
                    <TrendingUp className="h-3 w-3" />
                  ) : (
                    <TrendingDown className="h-3 w-3" />
                  )}
                  {formatSignedPctPoints(summary.forecast_gap_pct)}
                </span>
              </div>
              <div
                className={`mt-3 text-[28px] leading-none font-bold tracking-[-0.03em] num-mono ${
                  gapPositive ? "text-[#059669]" : "text-[#DC2626]"
                }`}
              >
                {formatSignedUsd(summary.forecast_gap_usd)}
              </div>
              <div className="mt-3 text-xs text-[#64748B] num-mono">
                CRM {formatUsd(summary.crm_weighted_total)} | ML{" "}
                <span className="font-semibold text-[#4F46E5]">
                  {formatUsd(summary.ml_calibrated_total)}
                </span>
              </div>
            </div>

            <div className="flex flex-col justify-between p-6">
              <div className="text-[13px] font-medium text-[#64748B]">High Risk Exposure</div>
              <div className="mt-3 text-[28px] leading-none font-bold tracking-[-0.03em] text-[#DC2626] num-mono">
                {formatUsd(summary.revenue_at_risk_usd)}
              </div>
              <div className="mt-3 text-xs text-[#64748B] num-mono">
                High Risk {summary.high_risk_count} | Watchlist {summary.watchlist_count} | Healthy{" "}
                {summary.healthy_count}
              </div>
            </div>
          </section>

          {/* Scored Results Table */}
          <section className="surface-card overflow-hidden rounded-2xl">
            <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-200/80 px-6 py-4">
              <h3 className="text-[15px] font-semibold tracking-[-0.01em] text-[#0F172A]">
                Scored Results ({result.filename})
              </h3>
              <button
                type="button"
                onClick={handleExportForecast}
                className="inline-flex h-9 items-center gap-1.5 rounded-lg bg-[#2563EB] px-3.5 text-xs font-semibold text-white transition-colors hover:bg-[#1D4ED8] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#2563EB]/30"
              >
                <Download className="h-3.5 w-3.5" />
                <span>Export Forecast CSV</span>
              </button>
            </div>

            <div className="overflow-x-auto">
              <table className="w-full min-w-[920px] table-fixed border-collapse text-left text-[13px]">
                <colgroup>
                  <col className="w-[56px]" />
                  <col className="w-[116px]" />
                  <col className="w-[12%]" />
                  <col className="w-[15%]" />
                  <col className="w-[11%]" />
                  <col className="w-[11%]" />
                  <col className="w-[12%]" />
                  <col className="w-[104px]" />
                  <col />
                </colgroup>
                <thead>
                  <tr className="border-b border-slate-200/80 bg-[#F8FAFC] text-xs font-medium text-[#64748B]">
                    <th className="px-5 py-3">#</th>
                    <th className="px-3 py-3">Opportunity</th>
                    <th className="px-3 py-3">Region</th>
                    <th className="px-3 py-3">Stage</th>
                    <th className="px-3 py-3 text-right">Amount</th>
                    <th className="px-3 py-3 text-right">ML Prob</th>
                    <th className="px-3 py-3 text-right">Forecast Gap</th>
                    <th className="px-3 py-3">Risk</th>
                    <th className="px-5 py-3">Primary Driver</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {result.rows.map((row) => (
                    <tr key={row.row_index} className="align-middle hover:bg-slate-50/90">
                      <td className="px-5 py-3 text-xs text-[#94A3B8] num-mono">
                        {row.row_index}
                      </td>
                      <td className="whitespace-nowrap px-3 py-3 text-xs font-semibold text-[#0F172A] num-mono">
                        {row.opportunity_number}
                      </td>
                      <td className="px-3 py-3">
                        <div className="truncate text-[#475569]">{row.region}</div>
                      </td>
                      <td className="px-3 py-3">
                        <div className="truncate text-[#475569]">{row.crm_stage}</div>
                      </td>
                      <td className="whitespace-nowrap px-3 py-3 text-right font-semibold text-[#0F172A] num-mono">
                        {formatUsd(row.amount_usd)}
                      </td>
                      <td className="whitespace-nowrap px-3 py-3 text-right font-semibold text-[#4F46E5] num-mono">
                        {formatPct(row.ml_win_probability)}
                      </td>
                      <td
                        className={`whitespace-nowrap px-3 py-3 text-right font-semibold num-mono ${
                          row.forecast_gap_usd >= 0 ? "text-[#059669]" : "text-[#DC2626]"
                        }`}
                      >
                        {formatSignedUsd(row.forecast_gap_usd)}
                      </td>
                      <td className="whitespace-nowrap px-3 py-3">
                        <RiskBadge tier={row.risk_tier} />
                      </td>
                      <td className="px-5 py-3" title={row.top_risk_driver}>
                        <div className="truncate text-xs text-[#64748B]">
                          {row.top_risk_driver}
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>
        </>
      )}
    </div>
  );
}
