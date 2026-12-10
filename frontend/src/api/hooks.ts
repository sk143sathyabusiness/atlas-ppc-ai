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
  workspace: (params: {
    category?: string;
    status_group?: string;
    search?: string;
    page?: number;
    page_size?: number;
  }) => ["tna-workspace", params] as const,
  uploads: ["uploads"] as const,
  workflow: ["workflow"] as const,
  workflowPos: (stage: string | null) => ["workflow-pos", stage] as const,
};

export function useImportCommitments() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (form: FormData) => api.importCommitments(form),
    onSuccess: () => client.invalidateQueries(),
  });
}

export function useWorkflow() {
  return useQuery({
    queryKey: keys.workflow,
    queryFn: () => api.workflow(),
    staleTime: 30_000,
  });
}

export function useWorkflowPos(stage: string | null) {
  return useQuery({
    queryKey: keys.workflowPos(stage),
    queryFn: () => api.workflowPos(stage ?? "all"),
    enabled: Boolean(stage),
    staleTime: 60_000,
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
  page?: number;
  page_size?: number;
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

export function useContacts(buyer?: string) {
  return useQuery({
    queryKey: ["contacts", buyer ?? ""] as const,
    queryFn: () => api.contacts(buyer),
  });
}

export function useCreateContact() {
  const invalidate = useInvalidateAll();
  return useMutation({
    mutationFn: (body: { buyer: string; contact_name: string; email: string }) =>
      api.createContact(body),
    onSuccess: invalidate,
  });
}

export function useDeleteContact() {
  const invalidate = useInvalidateAll();
  return useMutation({ mutationFn: api.deleteContact, onSuccess: invalidate });
}

export function useShareLinks(orderKey?: string) {
  return useQuery({
    queryKey: ["share-links", orderKey ?? ""] as const,
    queryFn: () => api.shareLinks(orderKey),
  });
}

export function useCreateShareLink() {
  const invalidate = useInvalidateAll();
  return useMutation({
    mutationFn: (body: { order_key: string; order_no: string; buyer: string }) =>
      api.createShareLink(body),
    onSuccess: invalidate,
  });
}

export function useRevokeShareLink() {
  const invalidate = useInvalidateAll();
  return useMutation({ mutationFn: api.revokeShareLink, onSuccess: invalidate });
}

export function useSendShareLink() {
  const invalidate = useInvalidateAll();
  return useMutation({
    mutationFn: ({ token, emails }: { token: string; emails: string[] }) =>
      api.sendShareLink(token, emails),
    onSuccess: invalidate,
  });
}

export function useQueries(params: { status?: string; buyer?: string } = {}) {
  return useQuery({
    queryKey: ["queries", params] as const,
    queryFn: () => api.queries(params),
    placeholderData: keepPreviousData,
  });
}

export function useCreateQuery() {
  const invalidate = useInvalidateAll();
  return useMutation({
    mutationFn: (body: Record<string, unknown>) => api.createQuery(body),
    onSuccess: invalidate,
  });
}

export function useQueryEvents(queryId: string | null) {
  return useQuery({
    queryKey: ["query-events", queryId ?? ""] as const,
    queryFn: () => api.queryEvents(queryId as string),
    enabled: Boolean(queryId),
  });
}

export function useTransitionQuery() {
  const invalidate = useInvalidateAll();
  return useMutation({
    mutationFn: ({ queryId, status, notes }: { queryId: string; status: string; notes: string }) =>
      api.transitionQuery(queryId, { status, notes }),
    onSuccess: invalidate,
  });
}

export function usePortal(token: string | undefined) {
  return useQuery({
    queryKey: ["portal", token ?? ""] as const,
    queryFn: () => api.portal(token as string),
    enabled: Boolean(token),
    retry: 0,
  });
}

export function usePortalQuery(token: string | undefined) {
  const invalidate = useInvalidateAll();
  return useMutation({
    mutationFn: (body: { subject: string; details: string; severity: string }) => {
      if (!token) throw new Error("Missing portal token.");
      return api.portalQuery(token, body);
    },
    onSuccess: invalidate,
  });
}

export function useFactoryPlan(params: { unit?: string; buyer?: string; search?: string } = {}) {
  return useQuery({
    queryKey: ["factory-plan", params] as const,
    queryFn: () => api.factoryPlan(params),
    placeholderData: keepPreviousData,
  });
}

export function useTicketMeta() {
  return useQuery({
    queryKey: ["ticket-meta"] as const,
    queryFn: api.ticketMeta,
  });
}

export function useTickets(
  params: { status?: string; to_department?: string; deadline_state?: string; search?: string } = {},
) {
  return useQuery({
    queryKey: ["tickets", params] as const,
    queryFn: () => api.tickets(params),
    placeholderData: keepPreviousData,
  });
}

export function useTicketEvents(ticketId: string | null) {
  return useQuery({
    queryKey: ["ticket-events", ticketId ?? ""] as const,
    queryFn: () => api.ticketEvents(ticketId as string),
    enabled: Boolean(ticketId),
  });
}

export function useCreateTicket() {
  const invalidate = useInvalidateAll();
  return useMutation({
    mutationFn: (body: Record<string, unknown>) => api.createTicket(body),
    onSuccess: invalidate,
  });
}

export function useTagTicket() {
  const invalidate = useInvalidateAll();
  return useMutation({
    mutationFn: ({
      ticketId,
      officials,
      note,
    }: {
      ticketId: string;
      officials: { name: string; email: string }[];
      note?: string;
    }) => api.tagTicket(ticketId, { officials, note }),
    onSuccess: invalidate,
  });
}

export function useTransitionTicket() {
  const invalidate = useInvalidateAll();
  return useMutation({
    mutationFn: ({ ticketId, body }: { ticketId: string; body: Record<string, unknown> }) =>
      api.transitionTicket(ticketId, body),
    onSuccess: invalidate,
  });
}
