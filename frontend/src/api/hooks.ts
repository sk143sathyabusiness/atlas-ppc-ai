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

/**
 * Scoped invalidation: refetch only the query families a write actually
 * changes, instead of every cached query on the page. Unknown or broad
 * writes fall back to the full flush via useInvalidateAll.
 */
function useScopedInvalidate(families: readonly (readonly string[])[]) {
  const client = useQueryClient();
  return () =>
    Promise.all(families.map((queryKey) => client.invalidateQueries({ queryKey })));
}

export function useWorkflow() {
  return useQuery({
    queryKey: keys.workflow,
    queryFn: () => api.workflow(),
    staleTime: 60_000,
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
    staleTime: 60_000,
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
  const invalidate = useScopedInvalidate([
    ["tna-workspace"],
    ["task-summary"],
    ["order"],
    ["dashboard"],
  ]);
  return useMutation({
    mutationFn: api.saveCommitment,
    onSuccess: invalidate,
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

export function useMailHealth(enabled = true) {
  return useQuery({
    queryKey: ["mail-health"] as const,
    queryFn: api.mailHealth,
    enabled,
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
  return useQuery({
    queryKey: keys.filters,
    queryFn: api.filters,
    // Buyer/process options only change on ingest (which flushes all queries).
    staleTime: 5 * 60_000,
  });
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

export function useImportCommitments() {
  const invalidate = useScopedInvalidate([
    ["tna-workspace"],
    ["task-summary"],
    ["dashboard"],
  ]);
  return useMutation({
    mutationFn: (form: FormData) => api.importCommitments(form),
    onSuccess: invalidate,
  });
}

function useInvalidateAll() {
  const client = useQueryClient();
  return () => client.invalidateQueries();
}

export function useCreateTask() {
  const invalidate = useScopedInvalidate([
    ["tasks"],
    ["task-summary"],
    ["dashboard"],
    ["overview"],
    ["order"],
  ]);
  return useMutation({
    mutationFn: (body: Record<string, unknown>) => api.createTask(body),
    onSuccess: invalidate,
  });
}

export function useCompleteTask() {
  const invalidate = useScopedInvalidate([
    ["tasks"],
    ["task-summary"],
    ["dashboard"],
    ["overview"],
    ["order"],
  ]);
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
  const invalidate = useInvalidateAll(); // an ingest can change every aggregate
  return useMutation({
    mutationFn: (form: FormData) => api.uploadExcel(form),
    onSuccess: invalidate,
  });
}

export function useContacts(buyer?: string, personType?: string) {
  return useQuery({
    queryKey: ["contacts", buyer ?? "", personType ?? ""] as const,
    queryFn: () => api.contacts(buyer, personType),
  });
}

export function useCreateContact() {
  const invalidate = useScopedInvalidate([["contacts"]]);
  return useMutation({
    mutationFn: (body: {
      buyer: string;
      contact_name: string;
      email: string;
      person_type?: "internal" | "client" | "merchandiser";
      department?: string;
    }) => api.createContact(body),
    onSuccess: invalidate,
  });
}

export function useDeleteContact() {
  const invalidate = useScopedInvalidate([["contacts"]]);
  return useMutation({ mutationFn: api.deleteContact, onSuccess: invalidate });
}

export function useShareLinks(orderKey?: string) {
  return useQuery({
    queryKey: ["share-links", orderKey ?? ""] as const,
    queryFn: () => api.shareLinks(orderKey),
  });
}

export function useCreateShareLink() {
  const invalidate = useScopedInvalidate([["share-links"]]);
  return useMutation({
    mutationFn: (body: { order_key: string; order_no: string; buyer: string }) =>
      api.createShareLink(body),
    onSuccess: invalidate,
  });
}

export function useRevokeShareLink() {
  const invalidate = useScopedInvalidate([["share-links"]]);
  return useMutation({ mutationFn: api.revokeShareLink, onSuccess: invalidate });
}

export function useSendShareLink() {
  const invalidate = useScopedInvalidate([["share-links"]]);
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
  const invalidate = useScopedInvalidate([
    ["queries"],
    ["query-events"],
    ["dashboard"],
  ]);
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
  const invalidate = useScopedInvalidate([
    ["queries"],
    ["query-events"],
    ["portal"],
    ["dashboard"],
  ]);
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
  const invalidate = useScopedInvalidate([
    ["queries"],
    ["portal"],
    ["dashboard"],
  ]);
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
  const invalidate = useScopedInvalidate([
    ["tickets"],
    ["ticket-meta"],
    ["ticket-events"],
    ["dashboard"],
  ]);
  return useMutation({
    mutationFn: (body: Record<string, unknown>) => api.createTicket(body),
    onSuccess: invalidate,
  });
}

export function useTagTicket() {
  const invalidate = useScopedInvalidate([
    ["tickets"],
    ["ticket-events"],
    ["dashboard"],
  ]);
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
  const invalidate = useScopedInvalidate([
    ["tickets"],
    ["ticket-meta"],
    ["ticket-events"],
  ]);
  return useMutation({
    mutationFn: ({ ticketId, body }: { ticketId: string; body: Record<string, unknown> }) =>
      api.transitionTicket(ticketId, body),
    onSuccess: invalidate,
  });
}

// --- three-person contacts portal (CSV import, PO session, merchandiser view)

export function usePortalAccess() {
  return useMutation({
    mutationFn: (body: { order_no: string; email: string }) => api.portalAccess(body),
  });
}

export function usePortalSession(token: string | null | undefined) {
  return useQuery({
    queryKey: ["portal-session", token ?? ""],
    queryFn: () => api.portalSession(token as string),
    enabled: Boolean(token),
  });
}

export function usePortalSessionOrder(
  token: string | null | undefined,
  orderKey: string | null | undefined,
) {
  return useQuery({
    queryKey: ["portal-session-order", token ?? "", orderKey ?? ""],
    queryFn: () => api.portalSessionOrder(token as string, orderKey as string),
    enabled: Boolean(token && orderKey),
  });
}

export function usePortalSessionOrderQuery(
  token: string | null | undefined,
  orderKey: string | null | undefined,
) {
  return useMutation({
    mutationFn: (body: { subject: string; details: string; severity: string }) => {
      if (!token || !orderKey) throw new Error("Missing portal session token or order.");
      return api.portalSessionOrderQuery(token, orderKey, body);
    },
  });
}

export function useContactsImport() {
  return useMutation({
    mutationFn: ({ type, file }: { type: string; file: File }) => api.contactsImport(type, file),
  });
}

export function useProfile(enabled = true) {
  return useQuery({
    queryKey: ["profile"] as const,
    queryFn: api.profile,
    enabled,
    staleTime: 5 * 60_000,
    // A missing or older backend must not block the workspace; the role then
    // falls back to the safe view-only default.
    retry: 0,
  });
}

export function useStaff(enabled = true) {
  return useQuery({
    queryKey: ["staff"] as const,
    queryFn: api.staff,
    enabled,
    retry: 0,
  });
}

/** Changing a role also refreshes the signed-in profile, so the menu updates. */
export function useUpdateStaff() {
  const invalidate = useScopedInvalidate([["staff"], ["profile"]]);
  return useMutation({
    mutationFn: ({
      id,
      ...body
    }: { id: string; role?: string; contact_name?: string; department?: string }) =>
      api.updateStaff(id, body),
    onSuccess: () => invalidate(),
  });
}

export function useSyncStaff() {
  const invalidate = useScopedInvalidate([["staff"]]);
  return useMutation({
    mutationFn: () => api.syncStaff(),
    onSuccess: () => invalidate(),
  });
}

export function useAddStaff() {
  const invalidate = useScopedInvalidate([["staff"], ["profile"]]);
  return useMutation({
    mutationFn: (body: {
      email: string;
      contact_name?: string;
      department?: string;
      role?: string;
    }) => api.addStaff(body),
    onSuccess: () => invalidate(),
  });
}

export function useSidebarOrder(enabled = true) {
  return useQuery({
    queryKey: ["sidebar-order"] as const,
    queryFn: api.sidebarOrder,
    enabled,
    staleTime: 5 * 60_000,
    retry: 0,
  });
}

export function useSaveSidebarOrder() {
  const invalidate = useScopedInvalidate([["sidebar-order"]]);
  return useMutation({
    mutationFn: (body: { groups: string[]; links: string[] }) => api.saveSidebarOrder(body),
    onSuccess: invalidate,
  });
}

export function useResetSidebarOrder() {
  const invalidate = useScopedInvalidate([["sidebar-order"]]);
  return useMutation({
    mutationFn: api.resetSidebarOrder,
    onSuccess: invalidate,
  });
}

export function useMerchandiserContext() {
  return useQuery({
    queryKey: ["merchandiser-context"],
    queryFn: api.merchandiserContext,
  });
}

export function useMerchandiserOrders(buyerKey: string | null) {
  return useQuery({
    queryKey: ["merchandiser-orders", buyerKey ?? ""],
    queryFn: () => api.merchandiserOrders(buyerKey as string),
    enabled: Boolean(buyerKey),
  });
}

export function useMerchandiserSendAccess() {
  return useMutation({
    mutationFn: (buyerKey: string) => api.merchandiserSendAccess(buyerKey),
  });
}

export function usePortalPreview(orderKey: string | null, buyerKey: string | null) {
  return useQuery({
    queryKey: ["portal-preview", orderKey ?? "", buyerKey ?? ""],
    queryFn: () => api.portalPreview(orderKey as string, buyerKey as string),
    enabled: Boolean(orderKey && buyerKey),
  });
}
