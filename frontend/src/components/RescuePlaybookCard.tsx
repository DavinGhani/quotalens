import { useEffect, useState } from "react";
import { Check, Copy, RefreshCw, Sparkles } from "lucide-react";

import { generateRescuePlan } from "../lib/api";
import type { RescuePlanResponse } from "../types/api";

interface RescuePlaybookCardProps {
  dealId: string;
}

export function RescuePlaybookCard({ dealId }: RescuePlaybookCardProps) {
  const [plan, setPlan] = useState<RescuePlanResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [checkedSteps, setCheckedSteps] = useState<Record<number, boolean>>({});
  const [copied, setCopied] = useState(false);

  useEffect(() => {
    setPlan(null);
    setError(null);
    setCheckedSteps({});
    setCopied(false);
  }, [dealId]);

  const handleGenerate = async (forceRegenerate: boolean) => {
    setLoading(true);
    setError(null);
    try {
      const res = await generateRescuePlan(dealId, { force_regenerate: forceRegenerate });
      setPlan(res);
      setCheckedSteps({});
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Failed to generate rescue playbook.");
    } finally {
      setLoading(false);
    }
  };

  const handleCopyEmail = async () => {
    if (!plan) {
      return;
    }
    const text = `Subject: ${plan.reengagement_subject}\n\n${plan.reengagement_body}`;
    try {
      await navigator.clipboard.writeText(text);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 2000);
    } catch {
      setCopied(false);
    }
  };

  const isFallback = plan?.provider === "rule_based_fallback";
  const doneCount = plan
    ? plan.ae_action_steps.filter((_, idx) => Boolean(checkedSteps[idx])).length
    : 0;

  return (
    <div className="flex h-full flex-col p-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2.5">
          <h2 className="text-[15px] font-semibold tracking-[-0.01em] text-[#0F172A]">
            AI Rescue Playbook
          </h2>
          {plan && (
            <span
              className={`rounded-md px-2 py-0.5 text-xs font-medium ring-1 ring-inset ${
                isFallback
                  ? "bg-[#FFFBEB] text-[#D97706] ring-amber-200/80"
                  : "bg-indigo-50 text-[#4F46E5] ring-indigo-200/80"
              }`}
            >
              {isFallback ? "Rule-Based Fallback" : plan.provider}
            </span>
          )}
        </div>

        {plan ? (
          <button
            type="button"
            onClick={() => handleGenerate(true)}
            disabled={loading}
            className="inline-flex h-8 items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-2.5 text-xs font-medium text-[#475569] transition-colors hover:bg-slate-50 hover:text-[#0F172A] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#2563EB]/30 disabled:opacity-50"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
            <span>Regenerate</span>
          </button>
        ) : (
          <button
            type="button"
            onClick={() => handleGenerate(false)}
            disabled={loading}
            className="inline-flex h-9 items-center gap-1.5 rounded-lg bg-[#0F172A] px-3.5 text-xs font-semibold text-white transition-colors hover:bg-slate-800 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#2563EB]/30 disabled:opacity-50"
          >
            <Sparkles className="h-3.5 w-3.5" />
            <span>{loading ? "Generating..." : "Generate Playbook"}</span>
          </button>
        )}
      </div>

      {error && (
        <div
          role="alert"
          className="mt-4 rounded-lg border border-red-200 bg-[#FEF2F2] px-3.5 py-2.5 text-xs text-[#DC2626]"
        >
          {error}
        </div>
      )}

      {loading && !plan ? (
        <div className="mt-5 flex-1 space-y-3" aria-busy="true">
          <div className="h-16 w-full rounded-xl skeleton-shimmer" />
          <div className="h-24 w-full rounded-xl skeleton-shimmer" />
          <div className="h-32 w-full rounded-xl skeleton-shimmer" />
        </div>
      ) : !plan ? (
        <div className="mt-5 flex flex-1 flex-col items-center justify-center rounded-xl border border-dashed border-slate-200 bg-[#F8FAFC] px-6 py-10 text-center">
          <p className="max-w-sm text-[13px] leading-relaxed text-[#475569]">
            Generate a diagnosis, 3 tactical AE steps, and a re-engagement email tailored to{" "}
            <span className="font-semibold text-[#0F172A] num-mono">{dealId}</span>.
          </p>
        </div>
      ) : (
        <div className="mt-5 flex-1 space-y-5">
          {/* Diagnosis */}
          <div className="rounded-xl bg-[#F8FAFC] p-4">
            <div className="text-xs font-semibold text-[#64748B]">Diagnosis</div>
            <p className="mt-1.5 text-[13px] leading-relaxed text-[#0F172A]">{plan.diagnosis}</p>
          </div>

          {/* Action Checklist */}
          <div>
            <div className="flex items-center justify-between text-xs">
              <span className="font-semibold text-[#64748B]">Action Steps</span>
              <span className="font-medium text-[#64748B] num-mono">
                {doneCount}/{plan.ae_action_steps.length} done
              </span>
            </div>
            <ul className="mt-2 space-y-2">
              {plan.ae_action_steps.map((step, idx) => {
                const isDone = Boolean(checkedSteps[idx]);
                return (
                  <li key={idx}>
                    <label className="flex cursor-pointer items-start gap-2.5 rounded-lg border border-slate-200/80 bg-white px-3.5 py-2.5 text-[13px] transition-colors hover:bg-slate-50">
                      <input
                        type="checkbox"
                        checked={isDone}
                        onChange={() =>
                          setCheckedSteps((prev) => ({ ...prev, [idx]: !prev[idx] }))
                        }
                        className="mt-0.5 h-4 w-4 rounded border-slate-300 text-[#2563EB] focus:ring-[#2563EB]/30"
                      />
                      <span
                        className={
                          isDone ? "text-[#94A3B8] line-through" : "leading-snug text-[#0F172A]"
                        }
                      >
                        {step}
                      </span>
                    </label>
                  </li>
                );
              })}
            </ul>
          </div>

          {/* Email Draft */}
          <div className="overflow-hidden rounded-xl border border-slate-200/90">
            <div className="flex items-center justify-between gap-2 border-b border-slate-200/80 bg-[#F8FAFC] px-4 py-2.5">
              <span className="text-xs font-semibold text-[#475569]">Re-engagement Email</span>
              <button
                type="button"
                onClick={handleCopyEmail}
                className="inline-flex items-center gap-1.5 rounded-md border border-slate-200 bg-white px-2.5 py-1 text-xs font-medium text-[#0F172A] transition-colors hover:bg-slate-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#2563EB]/30"
              >
                {copied ? (
                  <>
                    <Check className="h-3.5 w-3.5 text-[#059669]" />
                    <span className="text-[#059669]">Copied</span>
                  </>
                ) : (
                  <>
                    <Copy className="h-3.5 w-3.5 text-[#475569]" />
                    <span>Copy Email</span>
                  </>
                )}
              </button>
            </div>
            <div className="space-y-2 p-4 text-[13px]">
              <div className="text-xs text-[#64748B]">
                Subject:{" "}
                <span className="font-semibold text-[#0F172A]">{plan.reengagement_subject}</span>
              </div>
              <pre className="whitespace-pre-wrap font-sans text-[13px] leading-relaxed text-[#0F172A]">
                {plan.reengagement_body}
              </pre>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
