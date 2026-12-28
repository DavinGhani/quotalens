import { useEffect, useState } from "react";
import { ChevronDown, ChevronUp, Info, Send, Webhook } from "lucide-react";

import { escalateDiscord, fetchAuditLogs, syncHubSpot } from "../lib/api";
import { formatTimestamp } from "../lib/formatters";
import type {
  AuditLogItem,
  DiscordEscalateResponse,
  HubSpotSyncResponse,
} from "../types/api";
import { SyncStatusBadge } from "./RiskBadge";

interface CrmActionsCardProps {
  dealId: string;
}

interface ActionToast {
  tone: "info" | "success" | "warn" | "error";
  message: string;
}

interface PreviewEntry {
  targetSystem: string;
  status: string;
  executionMode: string;
  idempotencyKey: string;
  createdAt: string;
  payload: Record<string, unknown>;
}

function logToPreview(log: AuditLogItem): PreviewEntry {
  return {
    targetSystem: log.target_system,
    status: log.status,
    executionMode: log.execution_mode,
    idempotencyKey: log.idempotency_key,
    createdAt: log.created_at,
    payload: log.payload,
  };
}

export function CrmActionsCard({ dealId }: CrmActionsCardProps) {
  const [includeRescueTask, setIncludeRescueTask] = useState(true);
  const [discordNote, setDiscordNote] = useState("");
  const [hubspotBusy, setHubspotBusy] = useState(false);
  const [discordBusy, setDiscordBusy] = useState(false);
  const [toast, setToast] = useState<ActionToast | null>(null);
  const [lastPreview, setLastPreview] = useState<PreviewEntry | null>(null);
  const [accordionOpen, setAccordionOpen] = useState(false);

  useEffect(() => {
    let active = true;
    setToast(null);
    setDiscordNote("");
    setLastPreview(null);
    setAccordionOpen(false);

    fetchAuditLogs({ deal_id: dealId, limit: 1 })
      .then((res) => {
        if (active && res.items.length > 0) {
          setLastPreview(logToPreview(res.items[0]));
        }
      })
      .catch(() => {
        // Non-blocking preview fetch
      });

    return () => {
      active = false;
    };
  }, [dealId]);

  const applySyncResult = (result: HubSpotSyncResponse | DiscordEscalateResponse) => {
    setLastPreview({
      targetSystem: result.target_system,
      status: result.status,
      executionMode: result.execution_mode,
      idempotencyKey: result.idempotency_key,
      createdAt: result.created_at,
      payload: result.payload,
    });
    setAccordionOpen(true);

    if (result.status === "DUPLICATE_SKIPPED") {
      setToast({
        tone: "info",
        message: "Sync already recorded: duplicate skipped via idempotency key.",
      });
    } else if (result.status === "SYNCED" || result.status === "SENT") {
      setToast({
        tone: "success",
        message: result.response_summary,
      });
    } else if (result.status === "DRY_RUN_LOGGED") {
      setToast({
        tone: "warn",
        message: result.response_summary,
      });
    } else {
      setToast({
        tone: "error",
        message: result.response_summary,
      });
    }
  };

  const handleHubSpotSync = async () => {
    setHubspotBusy(true);
    setToast(null);
    try {
      const res = await syncHubSpot({
        deal_id: dealId,
        include_rescue_task: includeRescueTask,
      });
      applySyncResult(res);
    } catch (err: unknown) {
      setToast({
        tone: "error",
        message: err instanceof Error ? err.message : "Failed to sync with HubSpot.",
      });
    } finally {
      setHubspotBusy(false);
    }
  };

  const handleDiscordEscalate = async () => {
    setDiscordBusy(true);
    setToast(null);
    try {
      const res = await escalateDiscord({
        deal_id: dealId,
        note: discordNote.trim() || undefined,
      });
      applySyncResult(res);
    } catch (err: unknown) {
      setToast({
        tone: "error",
        message: err instanceof Error ? err.message : "Failed to escalate to Discord.",
      });
    } finally {
      setDiscordBusy(false);
    }
  };

  const toastStyles: Record<ActionToast["tone"], string> = {
    info: "bg-blue-50 text-[#1D4ED8] ring-blue-200/80",
    success: "bg-[#ECFDF5] text-[#059669] ring-emerald-200/80",
    warn: "bg-[#FFFBEB] text-[#D97706] ring-amber-200/80",
    error: "bg-[#FEF2F2] text-[#DC2626] ring-red-200/80",
  };

  return (
    <div className="flex h-full flex-col p-6">
      <h2 className="text-[15px] font-semibold tracking-[-0.01em] text-[#0F172A]">
        Closed-Loop CRM Actions
      </h2>

      <div className="mt-4 space-y-3">
        <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2">
          <button
            type="button"
            onClick={handleHubSpotSync}
            disabled={hubspotBusy || discordBusy}
            className="inline-flex h-10 items-center justify-center gap-2 rounded-lg bg-[#2563EB] px-4 text-xs font-semibold text-white transition-colors hover:bg-[#1D4ED8] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#2563EB]/30 disabled:opacity-50"
          >
            <Send className="h-3.5 w-3.5" />
            <span>{hubspotBusy ? "Syncing..." : "Push to HubSpot"}</span>
          </button>

          <button
            type="button"
            onClick={handleDiscordEscalate}
            disabled={hubspotBusy || discordBusy}
            className="inline-flex h-10 items-center justify-center gap-2 rounded-lg border border-slate-200 bg-white px-4 text-xs font-semibold text-[#0F172A] transition-colors hover:bg-slate-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#2563EB]/30 disabled:opacity-50"
          >
            <Webhook className="h-3.5 w-3.5 text-[#4F46E5]" />
            <span>{discordBusy ? "Sending..." : "Escalate to Discord"}</span>
          </button>
        </div>

        <label className="flex items-center gap-2 text-xs text-[#475569]">
          <input
            type="checkbox"
            checked={includeRescueTask}
            onChange={(e) => setIncludeRescueTask(e.target.checked)}
            className="h-4 w-4 rounded border-slate-300 text-[#2563EB] focus:ring-[#2563EB]/30"
          />
          <span>Attach rescue task in HubSpot CRM</span>
        </label>

        <input
          id="discord-note"
          type="text"
          aria-label="Optional Discord escalation note"
          value={discordNote}
          onChange={(e) => setDiscordNote(e.target.value)}
          maxLength={500}
          placeholder="Optional note for Discord #revops-deal-desk"
          className="h-10 w-full rounded-lg border border-slate-200 bg-white px-3 text-[13px] text-[#0F172A] placeholder:text-[#94A3B8] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#2563EB]/30"
        />
      </div>

      {toast && (
        <div
          role="status"
          className={`mt-4 flex items-start gap-2 rounded-lg px-3.5 py-2.5 text-xs font-medium ring-1 ring-inset ${toastStyles[toast.tone]}`}
        >
          <Info className="mt-0.5 h-3.5 w-3.5 shrink-0" />
          <span>{toast.message}</span>
        </div>
      )}

      {/* Last Sync Payload Accordion */}
      <div className="mt-5 flex flex-1 flex-col overflow-hidden rounded-xl border border-slate-200/90">
        <button
          type="button"
          onClick={() => setAccordionOpen((prev) => !prev)}
          aria-expanded={accordionOpen}
          className="flex w-full items-center justify-between bg-[#F8FAFC] px-4 py-3 text-left text-xs font-semibold text-[#0F172A] transition-colors hover:bg-slate-100/80 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-[#2563EB]/30"
        >
          <span className="flex items-center gap-2">
            <span>Last Sync Payload</span>
            {lastPreview && <SyncStatusBadge status={lastPreview.status} />}
          </span>
          {accordionOpen ? (
            <ChevronUp className="h-4 w-4 text-[#64748B]" />
          ) : (
            <ChevronDown className="h-4 w-4 text-[#64748B]" />
          )}
        </button>

        {accordionOpen && (
          <div className="flex-1 border-t border-slate-200/80 bg-white p-4">
            {lastPreview ? (
              <div className="space-y-3 text-xs">
                <div className="grid grid-cols-2 gap-2.5 rounded-lg bg-[#F8FAFC] p-3 num-mono">
                  <div>
                    <span className="font-sans text-[#64748B]">Target: </span>
                    <span className="font-semibold uppercase text-[#0F172A]">
                      {lastPreview.targetSystem}
                    </span>
                  </div>
                  <div>
                    <span className="font-sans text-[#64748B]">Mode: </span>
                    <span className="font-semibold text-[#0F172A]">
                      {lastPreview.executionMode}
                    </span>
                  </div>
                  <div className="truncate">
                    <span className="font-sans text-[#64748B]">Key: </span>
                    <span className="text-[#0F172A]">{lastPreview.idempotencyKey}</span>
                  </div>
                  <div>
                    <span className="font-sans text-[#64748B]">Time: </span>
                    <span className="text-[#0F172A]">
                      {formatTimestamp(lastPreview.createdAt)}
                    </span>
                  </div>
                </div>

                <pre className="max-h-56 overflow-auto rounded-lg bg-[#0F172A] p-3.5 text-xs leading-relaxed text-slate-100 num-mono">
                  {JSON.stringify(lastPreview.payload, null, 2)}
                </pre>
              </div>
            ) : (
              <p className="text-xs text-[#64748B]">
                No sync history recorded for {dealId} yet.
              </p>
            )}
          </div>
        )}
      </div>
    </div>
  );
}
