import { useCallback, useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { Code2, RefreshCw } from "lucide-react";

import { JsonDrawer } from "../components/JsonDrawer";
import { SyncStatusBadge } from "../components/RiskBadge";
import { TableSkeleton } from "../components/Skeletons";
import { fetchAuditLogs } from "../lib/api";
import { formatTimestamp } from "../lib/formatters";
import type { AuditLogItem } from "../types/api";

const TARGET_FILTERS = [
  { label: "All Targets", value: "" },
  { label: "HubSpot", value: "hubspot" },
  { label: "Discord", value: "discord" },
] as const;

const MODE_FILTERS = [
  { label: "All Modes", value: "" },
  { label: "DRY_RUN", value: "DRY_RUN" },
  { label: "LIVE", value: "LIVE" },
] as const;

export function AuditLogsPage() {
  const navigate = useNavigate();
  const [targetFilter, setTargetFilter] = useState("");
  const [modeFilter, setModeFilter] = useState("");
  const [logs, setLogs] = useState<AuditLogItem[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [selectedLog, setSelectedLog] = useState<AuditLogItem | null>(null);

  const loadLogs = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await fetchAuditLogs({
        target_system: targetFilter || undefined,
        execution_mode: modeFilter || undefined,
        limit: 100,
      });
      setLogs(res.items);
      setTotal(res.total);
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Failed to load audit logs.");
    } finally {
      setLoading(false);
    }
  }, [targetFilter, modeFilter]);

  useEffect(() => {
    void loadLogs();
  }, [loadLogs]);

  return (
    <div className="space-y-6">
      {/* Inline Segmented Filter Controls */}
      <section className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-3">
          <div
            className="inline-flex rounded-lg border border-slate-200 bg-white p-0.5 shadow-2xs"
            role="group"
            aria-label="Filter by target"
          >
            {TARGET_FILTERS.map((opt) => {
              const active = targetFilter === opt.value;
              return (
                <button
                  key={opt.label}
                  type="button"
                  onClick={() => setTargetFilter(opt.value)}
                  className={`h-8 rounded-md px-3 text-xs font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#2563EB]/30 ${
                    active
                      ? "bg-[#0F172A] text-white"
                      : "text-[#475569] hover:text-[#0F172A]"
                  }`}
                >
                  {opt.label}
                </button>
              );
            })}
          </div>

          <div
            className="inline-flex rounded-lg border border-slate-200 bg-white p-0.5 shadow-2xs"
            role="group"
            aria-label="Filter by mode"
          >
            {MODE_FILTERS.map((opt) => {
              const active = modeFilter === opt.value;
              return (
                <button
                  key={opt.label}
                  type="button"
                  onClick={() => setModeFilter(opt.value)}
                  className={`h-8 rounded-md px-3 text-xs font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#2563EB]/30 ${
                    active
                      ? "bg-[#0F172A] text-white"
                      : "text-[#475569] hover:text-[#0F172A]"
                  }`}
                >
                  {opt.label}
                </button>
              );
            })}
          </div>
        </div>

        <div className="flex items-center gap-3">
          <span className="text-xs font-medium text-[#64748B] num-mono">{total} entries</span>
          <button
            type="button"
            onClick={() => void loadLogs()}
            disabled={loading}
            className="inline-flex h-9 items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3 text-xs font-medium text-[#0F172A] shadow-2xs hover:bg-slate-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#2563EB]/30 disabled:opacity-50"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
            <span>Refresh</span>
          </button>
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

      {loading ? (
        <TableSkeleton rows={6} />
      ) : (
        <section className="surface-card overflow-hidden rounded-2xl">
          <div className="border-b border-slate-200/80 px-6 py-4">
            <h2 className="text-[15px] font-semibold tracking-[-0.01em] text-[#0F172A]">
              Sync History
            </h2>
          </div>

          {logs.length === 0 ? (
            <div className="flex flex-col items-center justify-center px-6 py-12 text-center">
              <p className="text-sm font-medium text-[#0F172A]">
                No sync logs match the current filter.
              </p>
              <button
                type="button"
                onClick={() => navigate("/deals")}
                className="mt-4 rounded-lg bg-[#0F172A] px-4 py-2 text-xs font-semibold text-white hover:bg-slate-800 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#2563EB]/30"
              >
                Open Deal Inspector
              </button>
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full min-w-[900px] table-fixed border-collapse text-left text-[13px]">
                <colgroup>
                  <col className="w-[170px]" />
                  <col className="w-[96px]" />
                  <col className="w-[96px]" />
                  <col className="w-[19%]" />
                  <col className="w-[96px]" />
                  <col className="w-[152px]" />
                  <col />
                  <col className="w-[126px]" />
                </colgroup>
                <thead>
                  <tr className="border-b border-slate-200/80 bg-[#F8FAFC] text-xs font-medium text-[#64748B]">
                    <th className="px-6 py-3">Timestamp</th>
                    <th className="px-3 py-3">Deal</th>
                    <th className="px-3 py-3">Target</th>
                    <th className="px-3 py-3">Action</th>
                    <th className="px-3 py-3">Mode</th>
                    <th className="px-3 py-3">Status</th>
                    <th className="px-3 py-3">Idempotency Key</th>
                    <th className="px-6 py-3 text-right">Payload</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {logs.map((item) => (
                    <tr key={item.id} className="align-middle hover:bg-slate-50/90">
                      <td className="whitespace-nowrap px-6 py-3.5 text-xs text-[#64748B] num-mono">
                        {formatTimestamp(item.created_at)}
                      </td>
                      <td className="whitespace-nowrap px-3 py-3.5 text-xs font-semibold num-mono">
                        <Link
                          to={`/deals/${item.deal_id}`}
                          className="text-[#2563EB] hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#2563EB]/30"
                        >
                          {item.deal_id}
                        </Link>
                      </td>
                      <td className="whitespace-nowrap px-3 py-3.5 text-xs font-semibold uppercase text-[#0F172A]">
                        {item.target_system}
                      </td>
                      <td className="px-3 py-3.5">
                        <div className="truncate text-xs text-[#475569] num-mono">
                          {item.action_type}
                        </div>
                      </td>
                      <td className="whitespace-nowrap px-3 py-3.5">
                        <span
                          className={`inline-flex rounded-md px-2 py-0.5 text-xs font-medium ring-1 ring-inset num-mono ${
                            item.execution_mode === "LIVE"
                              ? "bg-[#ECFDF5] text-[#059669] ring-emerald-200/70"
                              : "bg-[#FFFBEB] text-[#D97706] ring-amber-200/70"
                          }`}
                        >
                          {item.execution_mode}
                        </span>
                      </td>
                      <td className="whitespace-nowrap px-3 py-3.5">
                        <SyncStatusBadge status={item.status} />
                      </td>
                      <td className="px-3 py-3.5" title={item.idempotency_key}>
                        <div className="truncate text-xs text-[#64748B] num-mono">
                          {item.idempotency_key}
                        </div>
                      </td>
                      <td className="whitespace-nowrap px-6 py-3.5 text-right">
                        <button
                          type="button"
                          onClick={() => setSelectedLog(item)}
                          className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs font-medium text-[#0F172A] transition-colors hover:bg-slate-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#2563EB]/30"
                        >
                          <Code2 className="h-3.5 w-3.5 text-[#2563EB]" />
                          <span>Inspect</span>
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>
      )}

      <JsonDrawer log={selectedLog} onClose={() => setSelectedLog(null)} />
    </div>
  );
}
