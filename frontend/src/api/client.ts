import { supabase } from "../lib/supabase";
import type {
  BuyerRow,
  Commitment,
  Filters,
  HistoryEvent,
  OrderDetail,
  OrderPage,
  ProcessRow,
  StageRow,
  StagesResponse,
  Task,
  TaskSummary,
  TrendPoint,
  UploadBatch,
} from "../lib/types";

export const API_URL = (import.meta.env.VITE_API_URL ?? "http://127.0.0.1:8000").replace(
  /\/$/,
  "",
);
const API_KEY = import.meta.env.VITE_API_KEY ?? "";

export class ApiError extends Error {
  status: number;

  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers);
  headers.set("Accept", "application/json");
  if (API_KEY) headers.set("X-API-Key", API_KEY);
  if (supabase) {
    const { data } = await supabase.auth.getSession();
    const token = data.session?.access_token;
    if (token) headers.set("Authorization", `Bearer ${token}`);
  }
  if (init.body && !(init.body instanceof FormData)) {
    headers.set("Content-Type", "application/json");
  }

  let response: Response;
  try {
    response = await fetch(`${API_URL}${path}`, { ...init, headers });
  } catch {
    throw new ApiError(
      0,
      `Cannot reach the API at ${API_URL}. Is the backend running?`,
    );
  }

  if (!response.ok) {
    let detail = response.statusText;
    try {
      const body = (await response.json()) as { detail?: string };
      detail = body.detail ?? detail;
    } catch {
      /* non-JSON error body */
    }
    throw new ApiError(response.status, detail || `Request failed (${response.status})`);
  }

  if (response.status === 204) return undefined as T;
  return (await response.json()) as T;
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
  filters: () => request<Filters>("/api/meta/filters"),
  overview: () => request<import("../lib/types").Overview>("/api/analytics/overview"),
  stages: () => request<StagesResponse>("/api/analytics/stages"),
  trend: (weeks = 8) => request<TrendPoint[]>(`/api/analytics/delivery-trend${query({ weeks })}`),
  buyers: (limit = 10) => request<BuyerRow[]>(`/api/analytics/buyers${query({ limit })}`),
  cutToPack: () => request<import("../lib/types").CutToPack>("/api/analytics/cut-to-pack"),
  orders: (params: OrderQuery) => request<OrderPage>(`/api/orders${query({ ...params })}`),
  order: (key: string) => request<OrderDetail>(`/api/orders/${encodeURIComponent(key)}`),
  stageRows: (source: string, limit = 200) =>
    request<ProcessRow[]>(`/api/analytics/stage-rows${query({ source, limit })}`),
  tasks: (params: { process?: string; status?: string } = {}) =>
    request<Task[]>(`/api/tna/tasks${query({ ...params })}`),
  taskSummary: () => request<TaskSummary>("/api/tna/summary"),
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
  uploadExcel: (form: FormData) =>
    request<{
      upload_id: string;
      rows: number;
      skipped: number;
      source: string;
      sources?: { source: string; rows: number; skipped: number }[];
    }>("/api/uploads/excel", { method: "POST", body: form }),
};

export type { StageRow };
