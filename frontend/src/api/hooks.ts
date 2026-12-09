import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api, type OrderQuery } from "./client";

export const keys = {
  dashboard: ["dashboard"] as const,
  overview: ["overview"] as const,
  stages: ["stages"] as const,
  trend: (weeks: number) => ["trend", weeks] as const,
  buyers: ["buyers"] as const,
  filters: ["filters"] as const,
  orders: (params: OrderQuery) => ["orders", params] as const,
  order: (key: string) => ["order", key] as const,
  stageRows: (source: string) => ["stage-rows", source] as const,
  tasks: (params: { process?: string; status?: string }) => ["tasks", params] as const,
  taskSummary: ["task-summary"] as const,
  workspace: (params: { category?: string; status_group?: string; search?: string }) =>
    ["tna-workspace", params] as const,
  uploads: ["uploads"] as const,
};

export function useImportCommitments() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (form: FormData) => api.importCommitments(form),
    onSuccess: () => client.invalidateQueries(),
  });
}

export function useModule(name: string) {
  return useQuery({
    queryKey: ["module", name] as const,
    queryFn: () => api.module(name),
    staleTime: 30_000,
  });
}

export function useWorkspace(params: {
  category?: string;
  status_group?: string;
  search?: string;
}) {
  return useQuery({
    queryKey: keys.workspace(params),
    queryFn: () => api.workspace(params),
    placeholderData: keepPreviousData,
  });
}

export function useSaveCommitment() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: api.saveCommitment,
    onSuccess: () => client.invalidateQueries(),
  });
}

export function useDashboard() {
  return useQuery({ queryKey: keys.dashboard, queryFn: api.dashboard });
}

export function useAssistantStatus() {
  return useQuery({
    queryKey: ["assistant-status"] as const,
    queryFn: api.assistantStatus,
    staleTime: 5 * 60_000,
    retry: 0,
  });
}

export function useOverview() {
  return useQuery({ queryKey: keys.overview, queryFn: api.overview });
}

export function useStages() {
  return useQuery({ queryKey: keys.stages, queryFn: api.stages });
}

export function useTrend(weeks = 8) {
  return useQuery({ queryKey: keys.trend(weeks), queryFn: () => api.trend(weeks) });
}

export function useBuyers() {
  return useQuery({ queryKey: keys.buyers, queryFn: () => api.buyers() });
}

export function useFilters() {
  return useQuery({ queryKey: keys.filters, queryFn: api.filters });
}

export function useOrders(params: OrderQuery) {
  return useQuery({
    queryKey: keys.orders(params),
    queryFn: () => api.orders(params),
    // Keep the current page on screen while a new filter or page loads.
    placeholderData: keepPreviousData,
  });
}

export function useOrder(key: string) {
  return useQuery({
    queryKey: keys.order(key),
    queryFn: () => api.order(key),
    enabled: Boolean(key),
  });
}

export function useStageRows(source: string) {
  return useQuery({
    queryKey: keys.stageRows(source),
    queryFn: () => api.stageRows(source),
    enabled: Boolean(source),
  });
}

export function useTasks(params: { process?: string; status?: string }) {
  return useQuery({ queryKey: keys.tasks(params), queryFn: () => api.tasks(params) });
}

export function useTaskSummary() {
  return useQuery({ queryKey: keys.taskSummary, queryFn: api.taskSummary });
}

export function useUploads() {
  return useQuery({ queryKey: keys.uploads, queryFn: api.uploads });
}

function useInvalidateAll() {
  const client = useQueryClient();
  return () => client.invalidateQueries();
}

export function useCreateTask() {
  const invalidate = useInvalidateAll();
  return useMutation({
    mutationFn: (body: Record<string, unknown>) => api.createTask(body),
    onSuccess: invalidate,
  });
}

export function useCompleteTask() {
  const invalidate = useInvalidateAll();
  return useMutation({
    mutationFn: ({
      taskId,
      completed_by_process,
      completion_notes,
    }: {
      taskId: string;
      completed_by_process: string;
      completion_notes: string;
    }) =>
      api.completeTask(taskId, { completed_by_process, completion_notes }),
    onSuccess: invalidate,
  });
}

export function useUploadExcel() {
  const invalidate = useInvalidateAll();
  return useMutation({
    mutationFn: (form: FormData) => api.uploadExcel(form),
    onSuccess: invalidate,
  });
}
