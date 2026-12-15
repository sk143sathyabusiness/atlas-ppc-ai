import { authEnabled, getSupabase } from "../lib/supabase";
import type { CloudFile, CloudProvider, CloudProviderStatus } from "../lib/cloud";
import type {
  AssistantAnswer,
  AssistantStatus,
  BuyerRow,
  Commitment,
  Dashboard,
  Filters,
  HistoryEvent,
  MailHealth,
  FactoryPlanPayload,
  ModulePayload,
  OrderDetail,
  OrderPage,
  ProcessRow,
  StageRow,
  StagesResponse,
  Task,
  TaskSummary,
  TicketEvent,
  TicketMeta,
  TicketOfficial,
  TicketRow,
  TicketsPayload,
  TrendPoint,
  UploadBatch,
  UploadPreview,
  WorkspaceResponse,
  WorkflowPosPayload,
  WorkflowTree,
  BuyerContact,
  ContactImportResult,
  MerchandiserContext,
  PortalAccessResult,
  PortalOrderRow,
  PortalPayload,
  PortalSessionResponse,
  QueryRow,
  SendAccessResult,
  SidebarOrderPayload,
  StaffMember,
  StaffPayload,
} from "../lib/types";

export const API_URL = (() => {
  if (typeof location !== "undefined" && location.hostname.includes("atlasppcworkflow.dpdns.org")) {
    return "https://api.atlasppcworkflow.dpdns.org";
  }
  return (import.meta.env.VITE_API_URL ?? "http://127.0.0.1:8000").replace(/\/$/, "");
})();
const API_KEY = import.meta.env.VITE_API_KEY ?? "";

export class ApiError extends Error {
  status: number;

  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

// The access token is read once and reused until it nears expiry. Calling
// getSession() for every request added an auth round trip to each dashboard
// refresh, and parallel calls repeated it.
let cachedToken: { value: string; expiresAt: number; userId: string } | null = null;
let tokenRequest: Promise<string> | null = null;

/** Drop the cached bearer token (sign-out, account switch, rejected token). */
export function clearAccessTokenCache(): void {
  cachedToken = null;
}

function accessToken(forceRefresh = false): Promise<string> {
  if (!authEnabled) return Promise.resolve("");
  if (!forceRefresh && cachedToken && Date.now() < cachedToken.expiresAt) {
    return Promise.resolve(cachedToken.value);
  }
  if (!tokenRequest) {
    tokenRequest = (async (): Promise<string> => {
      const supabase = await getSupabase();
      if (!supabase) return "";
      const { data } = await supabase.auth.getSession();
      const session = data.session;
      if (!session) return "";
      cachedToken = {
        value: session.access_token,
        expiresAt: (session.expires_at ?? 0) * 1000 - 30_000,
        userId: session.user.id,
      };
      return cachedToken.value;
    })()
      .catch(() => "")
      .finally(() => {
        tokenRequest = null;
      });
  }
  return tokenRequest;
}

async function authHeaders(extra?: HeadersInit, forceRefresh = false): Promise<Headers> {
  const headers = new Headers(extra);
  headers.set("Accept", "application/json");
  if (API_KEY) headers.set("X-API-Key", API_KEY);
  const token = await accessToken(forceRefresh);
  if (token && !headers.has("Authorization")) {
    headers.set("Authorization", `Bearer ${token}`);
  }
  return headers;
}

const REQUEST_TIMEOUT_MS = 60_000;

/** Plain-English message for a non-JSON error body (e.g. Cloudflare 1102). */
function httpErrorMessage(status: number, bodyText: string): string {
  if (status === 503 && /1102|exceeded.*limits|subrequest/i.test(bodyText)) {
    return "The server ran out of capacity building this view. Wait a moment, then press Retry.";
  }
  if (status === 502 || status === 503 || status === 504) {
    return `The API gateway returned ${status}. Wait a moment, then press Retry.`;
  }
  return `Request failed (${status})`;
}

async function errorDetail(response: Response): Promise<string> {
  const text = await response.text().catch(() => "");
  try {
    const body = JSON.parse(text) as { detail?: string };
    if (body.detail) return body.detail;
  } catch {
    /* non-JSON error body */
  }
  return httpErrorMessage(response.status, text);
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  // Transient network resets and gateway 502/503/504s used to kill chunked
  // workbook uploads mid-file (and mislabel the batch "failed" even though
  // its rows had landed). Retry those — but only where a retry is safe:
  // reads, and the /api/uploads/* calls, whose batch/finish endpoints are
  // idempotent server-side. Other mutations are never auto-retried.
  const method = (init.method ?? "GET").toUpperCase();
  const retryable =
    method === "GET" || method === "HEAD" || path.startsWith("/api/uploads/");
  const delays = retryable ? [800, 2400] : [];
  let refreshed = false;

  for (let attempt = 0; ; attempt += 1) {
    if (attempt > 0) {
      await new Promise((resolve) => setTimeout(resolve, delays[attempt - 1]));
    }
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), REQUEST_TIMEOUT_MS);
    const callerSignal = init.signal;
    const onCallerAbort = () => controller.abort();
    callerSignal?.addEventListener("abort", onCallerAbort, { once: true });

    const call = async (forceRefresh: boolean): Promise<Response> => {
      const headers = await authHeaders(init.headers, forceRefresh);
      if (init.body && !(init.body instanceof FormData)) {
        headers.set("Content-Type", "application/json");
      }
      return fetch(`${API_URL}${path}`, { ...init, headers, signal: controller.signal });
    };

    try {
      let response: Response;
      try {
        response = await call(false);
      } catch {
        if (callerSignal?.aborted) throw new ApiError(0, "Request cancelled.");
        if (attempt < delays.length) continue;
        throw new ApiError(
          0,
          controller.signal.aborted
            ? `Request to ${API_URL} timed out after ${REQUEST_TIMEOUT_MS / 1000}s. Press Retry.`
            : `Cannot reach the API at ${API_URL}. Is the backend running?`,
        );
      }

      // A 401 with a cached token usually means the token rotated or expired
      // server-side: drop the cache, re-read the session, retry exactly once.
      if (
        response.status === 401 &&
        authEnabled &&
        cachedToken &&
        !refreshed &&
        !callerSignal?.aborted
      ) {
        refreshed = true;
        clearAccessTokenCache();
        const retryResponse = await call(true).catch(() => null);
        if (retryResponse) response = retryResponse;
      }

      if (!response.ok) {
        if (attempt < delays.length && [502, 503, 504].includes(response.status)) {
          continue;
        }
        throw new ApiError(response.status, await errorDetail(response));
      }

      if (response.status === 204) return undefined as T;
      return (await response.json()) as T;
    } finally {
      clearTimeout(timer);
      callerSignal?.removeEventListener("abort", onCallerAbort);
    }
  }
}

export type UploadProgressHandler = (info: { loaded: number; total: number }) => void;

/**
 * fetch cannot report upload progress, so multipart uploads go through XHR when
 * a progress listener is supplied. Everything else keeps using request().
 */
function uploadForm<T>(
  path: string,
  form: FormData,
  onProgress?: UploadProgressHandler,
): Promise<T> {
  if (!onProgress || typeof XMLHttpRequest === "undefined") {
    return request<T>(path, { method: "POST", body: form });
  }
  return new Promise<T>((resolve, reject) => {
    void (async () => {
      const headers = await authHeaders();
      const xhr = new XMLHttpRequest();
      xhr.open("POST", `${API_URL}${path}`);
      headers.forEach((value, key) => {
        // XHR adds the multipart boundary itself; never set Content-Type here.
        if (key.toLowerCase() !== "content-type") xhr.setRequestHeader(key, value);
      });
      xhr.upload.onprogress = (event) => {
        if (!event.lengthComputable) return;
        onProgress({ loaded: event.loaded, total: event.total });
      };
      xhr.onload = () => {
        let body: unknown = null;
        try {
          body = xhr.responseText ? JSON.parse(xhr.responseText) : null;
        } catch {
          /* non-JSON body */
        }
        if (xhr.status >= 200 && xhr.status < 300) {
          resolve(body as T);
          return;
        }
        const detail = (body as { detail?: string } | null)?.detail;
        reject(
          new ApiError(
            xhr.status,
            detail || httpErrorMessage(xhr.status, xhr.responseText || ""),
          ),
        );
      };
      xhr.onerror = () =>
        reject(new ApiError(0, `Cannot reach the API at ${API_URL}. Is the backend running?`));
      xhr.ontimeout = () =>
        reject(
          new ApiError(
            0,
            `Upload to ${API_URL} timed out. Check your connection, then try again.`,
          ),
        );
      xhr.onabort = () => reject(new ApiError(0, "Upload cancelled."));
      xhr.timeout = 5 * 60_000;
      xhr.send(form);
    })().catch(reject);
  });
}

function query(params: Record<string, string | number | undefined | null>): string {
  const search = new URLSearchParams();
  Object.entries(params).forEach(([key, value]) => {
    if (value !== undefined && value !== null && value !== "") {
      search.set(key, String(value));
    }
  });
  const text = search.toString();
  return text ? `?${text}` : "";
}

export interface OrderQuery {
  buyer?: string;
  process?: string;
  q?: string;
  from?: string;
  to?: string;
  page?: number;
  page_size?: number;
}

export const api = {
  health: () => request<{ status: string; database: string }>("/api/health"),
  profile: () => request<import("../lib/types").ProfilePayload>("/api/profile"),
  staff: () => request<StaffPayload>("/api/staff"),
  syncStaff: () =>
    request<{ added: string[]; skipped: number; failed: { email: string; reason: string }[]; limit: number }>(
      "/api/staff/sync",
      { method: "POST" },
    ),
  updateStaff: (
    id: string,
    body: { role?: string; contact_name?: string; department?: string },
  ) =>
    request<StaffMember>(`/api/staff/${encodeURIComponent(id)}`, {
      method: "PATCH",
      body: JSON.stringify(body),
    }),
  addStaff: (body: { email: string; contact_name?: string; department?: string; role?: string }) =>
    request<StaffMember>("/api/staff", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  mailHealth: () => request<MailHealth>("/api/health/mail"),
  sidebarOrder: () => request<SidebarOrderPayload>("/api/ui/sidebar-order"),
  saveSidebarOrder: (body: { groups: string[]; links: string[] }) =>
    request<SidebarOrderPayload>("/api/ui/sidebar-order", {
      method: "PUT",
      body: JSON.stringify(body),
    }),
  resetSidebarOrder: () =>
    request<SidebarOrderPayload>("/api/ui/sidebar-order", { method: "DELETE" }),
  filters: () => request<Filters>("/api/meta/filters"),
  dashboard: () => request<Dashboard>("/api/analytics/dashboard"),
  overview: () => request<import("../lib/types").Overview>("/api/analytics/overview"),
  stages: () => request<StagesResponse>("/api/analytics/stages"),
  trend: (weeks = 8) => request<TrendPoint[]>(`/api/analytics/delivery-trend${query({ weeks })}`),
  buyers: (limit = 10) => request<BuyerRow[]>(`/api/analytics/buyers${query({ limit })}`),
  cutToPack: () => request<import("../lib/types").CutToPack>("/api/analytics/cut-to-pack"),
  orders: (params: OrderQuery) => request<OrderPage>(`/api/orders${query({ ...params })}`),
  order: (key: string) => request<OrderDetail>(`/api/orders/${encodeURIComponent(key)}`),
  stageRows: (source: string, limit = 100) =>
    request<ProcessRow[]>(`/api/analytics/stage-rows${query({ source, limit })}`),
  tasks: (params: { process?: string; status?: string } = {}) =>
    request<Task[]>(`/api/tna/tasks${query({ ...params })}`),
  taskSummary: () => request<TaskSummary>("/api/tna/summary"),
  module: (name: string) => request<ModulePayload>(`/api/modules/${encodeURIComponent(name)}`),
  importCommitments: (form: FormData) =>
    request<{ imported: number; skipped: number; process: string }>(
      "/api/tna/commitments/import",
      { method: "POST", body: form },
    ),
  workspace: (params: { category?: string; status_group?: string; search?: string } = {}) =>
    request<WorkspaceResponse>(`/api/tna/workspace${query({ ...params })}`),
  saveCommitment: (body: {
    order_no: string;
    design_no: string;
    process: string;
    revised_commitment: string;
    feedback: string;
    updated_by_process: string;
  }) =>
    request<Commitment>("/api/tna/commitments", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  history: (orderNo: string) => request<HistoryEvent[]>(`/api/tna/history${query({ order_no: orderNo })}`),
  commitments: (orderNo: string) =>
    request<Commitment[]>(`/api/tna/commitments${query({ order_no: orderNo })}`),
  createTask: (body: Record<string, unknown>) =>
    request<Task>("/api/tna/tasks", { method: "POST", body: JSON.stringify(body) }),
  completeTask: (taskId: string, body: { completed_by_process: string; completion_notes: string }) =>
    request<Task>(`/api/tna/tasks/${encodeURIComponent(taskId)}/complete`, {
      method: "POST",
      body: JSON.stringify(body),
    }),
  uploads: () => request<UploadBatch[]>("/api/uploads"),
  uploadPreview: (form: FormData, onProgress?: UploadProgressHandler) =>
    uploadForm<UploadPreview>("/api/uploads/preview", form, onProgress),
  workflow: () => request<WorkflowTree>("/api/workflow"),
  workflowPos: (stage: string) =>
    request<WorkflowPosPayload>(`/api/workflow/pos${query({ stage })}`),
  factoryPlan: (params: { unit?: string; buyer?: string; search?: string; limit?: number } = {}) =>
    request<FactoryPlanPayload>(`/api/factory-plan${query(params)}`),
  ticketMeta: () => request<TicketMeta>("/api/tickets/meta"),
  tickets: (params: {
    status?: string;
    to_department?: string;
    deadline_state?: string;
    search?: string;
  } = {}) => request<TicketsPayload>(`/api/tickets${query(params)}`),
  createTicket: (body: Record<string, unknown>) =>
    request<TicketRow>("/api/tickets", { method: "POST", body: JSON.stringify(body) }),
  ticketEvents: (ticketId: string) =>
    request<TicketEvent[]>(`/api/tickets/${encodeURIComponent(ticketId)}/events`),
  tagTicket: (ticketId: string, body: { officials: TicketOfficial[]; note?: string }) =>
    request<TicketRow>(`/api/tickets/${encodeURIComponent(ticketId)}/tag`, {
      method: "POST",
      body: JSON.stringify(body),
    }),
  transitionTicket: (ticketId: string, body: Record<string, unknown>) =>
    request<TicketRow>(`/api/tickets/${encodeURIComponent(ticketId)}/transition`, {
      method: "POST",
      body: JSON.stringify(body),
    }),
  assistantStatus: () => request<AssistantStatus>("/api/assistant/status"),
  assistantAnswer: (question: string, signal?: AbortSignal) =>
    request<AssistantAnswer>("/api/assistant/answer", {
      method: "POST",
      body: JSON.stringify({ question }),
      signal,
    }),
  uploadExcel: (form: FormData, onProgress?: UploadProgressHandler) =>
    uploadForm<{
      upload_id: string;
      rows: number;
      skipped: number;
      source: string;
      sources?: { source: string; rows: number; skipped: number }[];
    }>("/api/uploads/excel", form, onProgress),
  uploadBegin: (body: { file_name: string; source: string; replace: boolean }) =>
    request<{ id: string; source: string; status: string }>("/api/uploads/begin", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  uploadBatch: (body: {
    upload_id: string;
    header: unknown[];
    rows: unknown[][];
    offset: number;
  }) =>
    request<{ rows: number; skipped: number; offset: number }>("/api/uploads/batch", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  uploadFinish: (body: {
    upload_id: string;
    rows: number;
    skipped: number;
    failed?: boolean;
    error?: string;
  }) =>
    request<{ upload_id: string; status: string }>("/api/uploads/finish", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  contacts: (buyer?: string, personType?: string) =>
    request<BuyerContact[]>(`/api/contacts${query({ buyer, person_type: personType })}`),
  createContact: (body: {
    buyer: string;
    contact_name: string;
    email: string;
    person_type?: "internal" | "client" | "merchandiser";
    department?: string;
  }) =>
    request<BuyerContact>("/api/contacts", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  deleteContact: (id: string) =>
    request<{ deleted: string }>(`/api/contacts/${encodeURIComponent(id)}`, { method: "DELETE" }),
  contactsImport: (type: string, file: File) => {
    const form = new FormData();
    form.append("file", file);
    return request<ContactImportResult>(`/api/contacts/import?type=${encodeURIComponent(type)}`, {
      method: "POST",
      body: form,
    });
  },
  shareLinks: (orderKey?: string) =>
    request<import("../lib/types").ShareLink[]>(
      `/api/contacts/share-links${query({ order_key: orderKey })}`,
    ),
  createShareLink: (body: { order_key: string; order_no: string; buyer: string }) =>
    request<import("../lib/types").ShareLink>("/api/contacts/share-links", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  revokeShareLink: (token: string) =>
    request<import("../lib/types").ShareLink>(
      `/api/contacts/share-links/${encodeURIComponent(token)}/revoke`,
      { method: "POST" },
    ),
  sendShareLink: (token: string, emails: string[]) =>
    request<import("../lib/types").ShareSendResult>(
      `/api/contacts/share-links/${encodeURIComponent(token)}/send`,
      { method: "POST", body: JSON.stringify({ emails }) },
    ),
  queries: (params: { status?: string; buyer?: string } = {}) =>
    request<import("../lib/types").QueryRow[]>(`/api/queries${query({ ...params })}`),
  createQuery: (body: Record<string, unknown>) =>
    request<import("../lib/types").QueryRow>("/api/queries", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  queryEvents: (queryId: string) =>
    request<import("../lib/types").QueryEvent[]>(
      `/api/queries/${encodeURIComponent(queryId)}/events`,
    ),
  transitionQuery: (queryId: string, body: { status: string; notes: string }) =>
    request<import("../lib/types").QueryRow>(
      `/api/queries/${encodeURIComponent(queryId)}/transition`,
      { method: "POST", body: JSON.stringify(body) },
    ),
  portal: (token: string) =>
    request<import("../lib/types").PortalPayload>(`/api/portal/${encodeURIComponent(token)}`),
  portalQuery: (token: string, body: { subject: string; details: string; severity: string }) =>
    request<import("../lib/types").QueryRow>(`/api/portal/${encodeURIComponent(token)}/queries`, {
      method: "POST",
      body: JSON.stringify(body),
    }),
  portalAccess: (body: { order_no: string; email: string }) =>
    request<PortalAccessResult>("/api/portal/access", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  portalSession: (token: string) =>
    request<PortalSessionResponse>(`/api/portal/session`, {
      headers: { Authorization: `Bearer ${token}` },
    }),
  portalSessionOrder: (token: string, orderKey: string) =>
    request<PortalPayload>(
      `/api/portal/session/order?order_key=${encodeURIComponent(orderKey)}`,
      { headers: { Authorization: `Bearer ${token}` } },
    ),
  portalSessionOrderQuery: (
    token: string,
    orderKey: string,
    body: { subject: string; details: string; severity: string },
  ) =>
    request<QueryRow>(
      `/api/portal/session/order/queries?order_key=${encodeURIComponent(orderKey)}`,
      {
        method: "POST",
        headers: { Authorization: `Bearer ${token}` },
        body: JSON.stringify(body),
      },
    ),
  portalPreview: (orderKey: string, buyerKey: string) =>
    request<PortalPayload>(
      `/api/portal/preview?order_key=${encodeURIComponent(orderKey)}&buyer_key=${encodeURIComponent(buyerKey)}`,
    ),
  merchandiserContext: () => request<MerchandiserContext>("/api/merchandiser/context"),
  merchandiserOrders: (buyerKey: string) =>
    request<{ orders: PortalOrderRow[] }>(
      `/api/merchandiser/orders?buyer_key=${encodeURIComponent(buyerKey)}`,
    ),
  merchandiserSendAccess: (buyerKey: string) =>
    request<SendAccessResult>("/api/merchandiser/send-access", {
      method: "POST",
      body: JSON.stringify({ buyer_key: buyerKey }),
    }),

  // Cloud drives (Google Drive / Dropbox / OneDrive).
  cloudProviders: () => request<CloudProviderStatus[]>("/api/cloud/providers"),
  cloudTokens: () =>
    request<{ provider: CloudProvider; expires_at: string | null }[]>("/api/cloud/tokens"),
  cloudAuthUrl: (provider: CloudProvider) =>
    request<{ auth_url: string }>(`/api/cloud/auth/${provider}`),
  cloudFiles: (provider: CloudProvider, folder?: string) =>
    request<CloudFile[]>(`/api/cloud/files/${provider}${query({ folder })}`),
  ingestCloudFile: (provider: CloudProvider, fileId: string, name?: string, replace = true) =>
    request<{ upload_id: string; file_name: string; source: string; rows: number; skipped: number }>(
      `/api/cloud/ingest/${provider}/${encodeURIComponent(fileId)}${query({
        name,
        replace: replace ? "true" : "false",
      })}`,
      { method: "POST" },
    ),
  cloudSync: () =>
    request<{ provider?: string; upload_id?: string; rows?: number; error?: string }[]>(
      "/api/cloud/sync",
    ),
  disconnectCloud: (provider: CloudProvider) =>
    request<void>(`/api/cloud/tokens/${provider}`, { method: "DELETE" }),
};

export type { StageRow };
