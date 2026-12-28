/**
 * Typed HTTP client for QuotaLens FastAPI backend endpoints (/api/*).
 */

import type {
  AuditLogsResponse,
  BatchScoreResponse,
  DealDetailResponse,
  DealsListResponse,
  DiscordEscalateRequest,
  DiscordEscalateResponse,
  HealthResponse,
  HubSpotSyncRequest,
  HubSpotSyncResponse,
  OverviewResponse,
  RescuePlanRequest,
  RescuePlanResponse,
  SimulateRequest,
  SimulateResponse,
} from "../types/api";

export class ApiError extends Error {
  status: number;
  detail: string;

  constructor(status: number, detail: string) {
    super(detail);
    this.name = "ApiError";
    this.status = status;
    this.detail = detail;
  }
}

function buildQuery(params: Record<string, string | number | boolean | null | undefined>): string {
  const search = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value !== undefined && value !== null && String(value).trim() !== "") {
      search.set(key, String(value));
    }
  }
  const qs = search.toString();
  return qs ? `?${qs}` : "";
}

async function requestJson<T>(url: string, init?: RequestInit): Promise<T> {
  const response = await fetch(url, init);
  if (!response.ok) {
    let detail = `Request failed with HTTP ${response.status}`;
    try {
      const errBody = (await response.json()) as { detail?: unknown };
      if (typeof errBody.detail === "string") {
        detail = errBody.detail;
      } else if (Array.isArray(errBody.detail) && errBody.detail.length > 0) {
        const first = errBody.detail[0] as { msg?: string };
        if (first?.msg) {
          detail = first.msg;
        }
      }
    } catch {
      const text = await response.text().catch(() => "");
      if (text) {
        detail = text.slice(0, 200);
      }
    }
    throw new ApiError(response.status, detail);
  }
  return (await response.json()) as T;
}

export function fetchHealth(): Promise<HealthResponse> {
  return requestJson<HealthResponse>("/api/health");
}

export function fetchOverview(filters?: {
  region?: string | null;
  route_to_market?: string | null;
  risk_tier?: string | null;
}): Promise<OverviewResponse> {
  const qs = buildQuery({
    region: filters?.region,
    route_to_market: filters?.route_to_market,
    risk_tier: filters?.risk_tier,
  });
  return requestJson<OverviewResponse>(`/api/overview${qs}`);
}

export function fetchDeals(params?: {
  search?: string;
  region?: string;
  route_to_market?: string;
  risk_tier?: string;
  crm_stage?: string;
  sort_by?: string;
  page?: number;
  limit?: number;
}): Promise<DealsListResponse> {
  const qs = buildQuery({
    search: params?.search,
    region: params?.region,
    route_to_market: params?.route_to_market,
    risk_tier: params?.risk_tier,
    crm_stage: params?.crm_stage,
    sort_by: params?.sort_by,
    page: params?.page,
    limit: params?.limit,
  });
  return requestJson<DealsListResponse>(`/api/deals${qs}`);
}

export function fetchDealDetail(dealId: string): Promise<DealDetailResponse> {
  return requestJson<DealDetailResponse>(`/api/deals/${encodeURIComponent(dealId)}`);
}

export function simulateDeal(
  dealId: string,
  payload: SimulateRequest,
  signal?: AbortSignal,
): Promise<SimulateResponse> {
  return requestJson<SimulateResponse>(`/api/deals/${encodeURIComponent(dealId)}/simulate`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
    signal,
  });
}

export function generateRescuePlan(
  dealId: string,
  payload: RescuePlanRequest = {},
): Promise<RescuePlanResponse> {
  return requestJson<RescuePlanResponse>(`/api/deals/${encodeURIComponent(dealId)}/rescue-plan`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
}

export function syncHubSpot(payload: HubSpotSyncRequest): Promise<HubSpotSyncResponse> {
  return requestJson<HubSpotSyncResponse>("/api/integrations/hubspot/sync", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
}

export function escalateDiscord(payload: DiscordEscalateRequest): Promise<DiscordEscalateResponse> {
  return requestJson<DiscordEscalateResponse>("/api/integrations/discord/escalate", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
}

export function scoreBatchCsv(options: {
  file?: File;
  useSample?: boolean;
}): Promise<BatchScoreResponse> {
  if (options.useSample) {
    return requestJson<BatchScoreResponse>("/api/batch/score?use_sample=true", {
      method: "POST",
    });
  }
  const formData = new FormData();
  if (options.file) {
    formData.append("file", options.file);
  }
  return requestJson<BatchScoreResponse>("/api/batch/score", {
    method: "POST",
    body: formData,
  });
}

export function fetchAuditLogs(params?: {
  target_system?: string;
  execution_mode?: string;
  deal_id?: string;
  limit?: number;
}): Promise<AuditLogsResponse> {
  const qs = buildQuery({
    target_system: params?.target_system,
    execution_mode: params?.execution_mode,
    deal_id: params?.deal_id,
    limit: params?.limit,
  });
  return requestJson<AuditLogsResponse>(`/api/audit-logs${qs}`);
}
