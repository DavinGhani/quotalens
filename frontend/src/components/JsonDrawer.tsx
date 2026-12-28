import { useEffect, useState } from "react";
import { Check, Copy, X } from "lucide-react";

import { formatTimestamp } from "../lib/formatters";
import type { AuditLogItem } from "../types/api";
import { SyncStatusBadge } from "./RiskBadge";

interface JsonDrawerProps {
  log: AuditLogItem | null;
  onClose: () => void;
}

export function JsonDrawer({ log, onClose }: JsonDrawerProps) {
  const [copied, setCopied] = useState(false);

  useEffect(() => {
    setCopied(false);
    if (!log) {
      return;
    }
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        onClose();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [log, onClose]);

  if (!log) {
    return null;
  }

  const prettyJson = JSON.stringify(log.payload, null, 2);

  const handleCopy = async () => {
    try {
      await navigator.clipboard.writeText(prettyJson);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 2000);
    } catch {
      setCopied(false);
    }
  };

  return (
    <div
      className="fixed inset-0 z-50 flex justify-end"
      role="dialog"
      aria-modal="true"
      aria-labelledby="json-drawer-title"
    >
      <div
        className="fixed inset-0 bg-slate-900/30 backdrop-blur-[1px]"
        onClick={onClose}
      />

      <div className="relative z-10 flex h-full w-full max-w-xl flex-col border-l border-slate-200 bg-white shadow-2xl">
        <div className="flex items-center justify-between gap-3 border-b border-slate-200/80 px-6 py-4">
          <div className="flex min-w-0 items-center gap-2.5">
            <h2
              id="json-drawer-title"
              className="text-[15px] font-semibold tracking-[-0.01em] text-[#0F172A]"
            >
              Payload Inspector
            </h2>
            <SyncStatusBadge status={log.status} />
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close drawer"
            className="rounded-lg border border-slate-200 p-1.5 text-[#475569] hover:bg-slate-50 hover:text-[#0F172A] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#2563EB]/30"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="flex-1 space-y-5 overflow-y-auto p-6">
          <div className="grid grid-cols-2 gap-3.5 rounded-xl bg-[#F8FAFC] p-4 text-xs">
            <div>
              <div className="text-[#64748B]">Deal ID</div>
              <div className="mt-1 font-semibold text-[#0F172A] num-mono">{log.deal_id}</div>
            </div>
            <div>
              <div className="text-[#64748B]">Target</div>
              <div className="mt-1 font-semibold uppercase text-[#0F172A]">
                {log.target_system}
              </div>
            </div>
            <div>
              <div className="text-[#64748B]">Mode</div>
              <div className="mt-1 font-semibold text-[#0F172A] num-mono">
                {log.execution_mode}
              </div>
            </div>
            <div>
              <div className="text-[#64748B]">HTTP Status</div>
              <div className="mt-1 font-semibold text-[#0F172A] num-mono">
                {log.http_status ?? "N/A"}
              </div>
            </div>
            <div className="col-span-2">
              <div className="text-[#64748B]">Idempotency Key</div>
              <div className="mt-1 font-medium text-[#0F172A] num-mono">
                {log.idempotency_key}
              </div>
            </div>
            <div className="col-span-2">
              <div className="text-[#64748B]">Timestamp</div>
              <div className="mt-1 font-medium text-[#0F172A] num-mono">
                {formatTimestamp(log.created_at)}
              </div>
            </div>
          </div>

          <div className="rounded-xl border border-slate-200/80 p-4">
            <div className="text-xs font-semibold text-[#64748B]">Server Summary</div>
            <p className="mt-1.5 text-[13px] leading-relaxed text-[#0F172A]">
              {log.response_summary}
            </p>
          </div>

          <div>
            <div className="mb-2 flex items-center justify-between">
              <span className="text-xs font-semibold text-[#64748B]">Request Payload JSON</span>
              <button
                type="button"
                onClick={handleCopy}
                className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-2.5 py-1 text-xs font-medium text-[#0F172A] hover:bg-slate-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#2563EB]/30"
              >
                {copied ? (
                  <>
                    <Check className="h-3.5 w-3.5 text-[#059669]" />
                    <span className="text-[#059669]">Copied</span>
                  </>
                ) : (
                  <>
                    <Copy className="h-3.5 w-3.5 text-[#475569]" />
                    <span>Copy JSON</span>
                  </>
                )}
              </button>
            </div>

            <pre className="overflow-x-auto rounded-xl bg-[#0F172A] p-4 text-xs leading-relaxed text-slate-100 num-mono">
              {prettyJson}
            </pre>
          </div>
        </div>
      </div>
    </div>
  );
}
