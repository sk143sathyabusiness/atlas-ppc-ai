export interface UploadBatch {
  id: string;
  file_name: string;
  source: string;
  status: "processing" | "completed" | "failed";
  row_counts: Record<string, number>;
  error?: string | null;
  created_at: string;
  completed_at?: string | null;
}

export interface Overview {
  orders: number;
  buyers: number;
  designs: number;
  skus: number;
  po_qty: number;
  shipped_qty: number;
  balance_qty: number;
  completion_pct: number;
  due_in_7_days: number;
  overdue_orders: number;
  open_tasks: number;
  overdue_tasks: number;
  last_upload: UploadBatch | null;
}

export interface StageRow {
  source: string;
  rows: number;
  orders: number;
  ordered_qty: number;
  delivered_qty: number;
  balance_qty: number;
  completion_pct: number;
}

export interface CutToPack extends StageRow {
  process_mix: { process: string; skus: number }[];
}

export interface StagesResponse {
  stages: StageRow[];
  cut_to_pack: CutToPack;
}

export interface TrendPoint {
  week: string;
  week_start: string;
  qty: number;
  orders: number;
  overdue: boolean;
}

export interface BuyerRow {
  buyer: string;
  qty: number;
  orders: number;
}

export interface OrderRow {
  order_key: string;
  order_no: string;
  buyer: string;
  designs: number;
  skus: number;
  po_qty: number;
  delivered_qty: number;
  balance_qty: number;
  ex_factory: string | null;
  processes: string[];
  completion_pct: number;
}

export interface OrderPage {
  items: OrderRow[];
  total: number;
  page: number;
  page_size: number;
  pages: number;
}

export interface MasterSku {
  id: number;
  order_no: string;
  design_no: string;
  buyer: string;
  product: string;
  size: string;
  colour: string;
  po_qty: number;
  shipped_qty: number;
  ex_factory: string | null;
  process_raw: string;
  processes: string[];
}

export interface ProcessRow {
  id: number;
  source: string;
  order_no: string;
  design_no: string;
  buyer: string;
  product: string;
  colour: string;
  process_name: string;
  order_qty: number;
  delivered_qty: number;
  balance_qty: number;
  commitment_date: string | null;
  status: string;
}

export interface Task {
  task_id: string;
  entity_key: string;
  order_no: string;
  design_no: string;
  buyer: string;
  source_process: string;
  assigned_process: string;
  created_by_process: string;
  task_type: string;
  title: string;
  details: string;
  priority: "Low" | "Normal" | "High" | "Critical";
  due_at: string | null;
  status: "Pending" | "Completed";
  created_at: string;
  completed_at?: string | null;
  completed_by_process?: string | null;
  completion_notes?: string;
  days_overdue?: number;
  is_overdue?: boolean;
}

export interface Commitment {
  entity_key: string;
  order_no: string;
  design_no: string;
  process: string;
  revised_commitment: string;
  revised_date: string;
  feedback: string;
  updated_by_process: string;
  updated_at: string;
}

export interface HistoryEvent {
  event_id: number;
  entity_key: string;
  process: string;
  event_type: string;
  actor_process: string;
  target_process: string;
  details: string;
  old_value: string;
  new_value: string;
  created_at: string;
}

export interface OrderDetail {
  order_key: string;
  order_no: string;
  buyer: string;
  po_qty: number;
  shipped_qty: number;
  delivered_qty: number;
  balance_qty: number;
  ex_factory: string | null;
  processes: string[];
  skus: MasterSku[];
  stages: ProcessRow[];
  tasks: Task[];
  commitments: Commitment[];
  history: HistoryEvent[];
}

export interface Filters {
  buyers: string[];
  processes: string[];
  sources: string[];
  ex_factory_from: string | null;
  ex_factory_to: string | null;
  uploads: UploadBatch[];
}

export interface TaskSummary {
  total: number;
  pending: number;
  completed: number;
  overdue: number;
  today: string;
}

export interface WatchRow {
  order_key: string;
  order_no: string;
  buyer: string;
  ex_factory: string;
  days_left: number;
  overdue: boolean;
  po_qty: number;
  shipped_qty: number;
  balance_qty: number;
  completion_pct: number;
  processes: string[];
}

/** One payload for the whole overview screen. */
export interface Dashboard {
  overview: Overview;
  stages: StagesResponse;
  trend: TrendPoint[];
  buyers: BuyerRow[];
  watchlist: WatchRow[];
}

/** One row of the TNA workspace (order / design / process). */
export interface WorkspaceRow {
  entity_key: string;
  order_no: string;
  design_no: string;
  buyer: string;
  process: string;
  owner: string;
  category: string;
  commitment_date: string | null;
  current_commitment: string | null;
  completed_date: string | null;
  quantity: number;
  completed_qty: number;
  status: string;
  status_type: "ONTIME" | "DELAY" | "PENDING" | "NA";
  status_group: string;
  delay_days: number | null;
  ageing_days: number;
  feedback?: string;
}

export interface CategoryCounts {
  total: number;
  pending: number;
  overdue: number;
}

export interface WorkspaceResponse {
  items: WorkspaceRow[];
  total: number;
  page: number;
  page_size: number;
  pages: number;
  categories: string[];
  status_groups: string[];
  counts: Record<string, number>;
  by_category: Record<string, CategoryCounts>;
  generated_at: string;
}

export interface AssistantStatus {
  enabled: boolean;
  model: string | null;
  mode?: string;
}

export interface AssistantAnswer {
  answer: string;
  bullets: string[];
  source_screen: string;
}

export interface ChatTurn {
  role: "user" | "assistant";
  content: string;
}

export interface ModuleKpi {
  label: string;
  value: string | number;
  hint?: string | null;
  tone?: "default" | "good" | "warn" | "bad";
}

export interface ModulePoint {
  label: string;
  value: number;
  hint?: string;
}

export interface ModuleSeries {
  title: string;
  points: ModulePoint[];
}

export interface ModuleTable {
  title: string;
  columns: { key: string; label: string; align?: "right" }[];
  rows: Record<string, unknown>[];
}

export interface ModulePayload {
  module: string;
  title: string;
  subtitle: string;
  kpis: ModuleKpi[];
  series: ModuleSeries[];
  tables: ModuleTable[];
  notes: string[];
  generated_at: string;
}

export interface BuyerContact {
  id: string;
  buyer: string;
  contact_name: string;
  email: string;
  created_by: string;
  created_at: string;
  person_type?: "internal" | "client" | "merchandiser";
  department?: string;
  buyers?: string[];
}

export interface ShareLink {
  token: string;
  order_key: string;
  order_no: string;
  buyer: string;
  created_by: string;
  revoked: boolean;
  created_at: string;
  expires_at: string | null;
  url: string;
  expired: boolean;
  active: boolean;
}

export interface ShareSendResult {
  url: string;
  sent: number;
  failed: number;
  skipped: number;
  results: { status: string; recipient: string; error?: string }[];
}

export type QueryStatus = "Open" | "Acknowledged" | "Escalated" | "Resolved" | "Closed";
export type QuerySeverity = "Low" | "Normal" | "High" | "Critical";

export interface QueryRow {
  query_id: string;
  order_key: string;
  order_no: string;
  buyer: string;
  raised_by: string;
  raised_via: "internal" | "portal";
  subject: string;
  details: string;
  severity: QuerySeverity;
  status: QueryStatus;
  assigned_to: string;
  escalation_level: number;
  created_at: string;
  updated_at: string;
  resolved_at?: string | null;
  closed_at?: string | null;
  is_open?: boolean;
}

export interface QueryEvent {
  event_id: number;
  query_id: string;
  event_type: string;
  actor: string;
  old_value: string;
  new_value: string;
  details: string;
  created_at: string;
}

export interface PortalPayload {
  order: OrderDetail;
  queries: QueryRow[];
  buyer: string;
  expires_at?: string | null;
}

export interface ContactImportResult {
  imported: number;
  updated: number;
  skipped: { row: number; reason: string }[];
  warnings: { buyer: string; reason: string }[];
}

export interface PortalAccessResult {
  token: string;
  email: string;
  buyer_key: string;
}

export interface PortalOrderRow {
  order_key: string;
  order_no: string;
  ex_factory: string | null;
  completion_pct: number;
}

export interface PortalSessionResponse {
  orders: PortalOrderRow[];
}

export interface MerchandiserContact {
  name: string;
  email: string;
  department: string;
  buyers: string[];
}

export interface MerchandiserContext {
  merchandiser: boolean;
  contacts: MerchandiserContact[];
  buyers: string[];
}

export interface SendAccessResult {
  sent: number;
  failed: number;
  skipped: number;
  results: { status: string; recipient: string; error?: string }[];
  buyer_key: string;
}

export type WorkflowTone =
  | "ink"
  | "sky"
  | "indigo"
  | "violet"
  | "amber"
  | "emerald"
  | "rose"
  | "slate";

export interface WorkflowNode {
  id: string;
  label: string;
  tone: WorkflowTone;
  metric?: string;
  detail?: string;
  completion?: number;
  route?: string;
  children: WorkflowNode[];
}

export interface WorkflowTree {
  root: WorkflowNode;
  generated_at: string | null;
}

export interface UploadPreview {
  file_name: string;
  source: string;
  header: string[];
  columns: string[];
  rows: Record<string, unknown>[];
  total_rows: number;
  skipped: number;
  truncated: boolean;
}

export interface WorkflowStageProgress {
  ordered_qty: number;
  delivered_qty: number;
  balance_qty: number;
  completion_pct: number;
}

export interface WorkflowPos {
  order_key: string;
  order_no: string;
  buyer: string;
  current_stage: string;
  current_stage_label: string;
  completion_pct: number;
  shipment_pct: number;
  stage_completion_pct?: number;
  stages: Record<string, WorkflowStageProgress>;
}

export interface WorkflowPosPayload {
  stage: string;
  generated_at: string | null;
  stale?: boolean;
  hint?: string;
  orders: WorkflowPos[];
}

export interface FactoryPlanUnitSummary {
  unit: string;
  lines: number;
  rows: number;
  qty: number;
  target: number;
  yd_ready: number;
  fdfp_ready: number;
  trims_ready: number;
}

export interface FactoryPlanRow {
  id: number;
  unit: string;
  line: string;
  plan_date: string | null;
  yd_status: string;
  fdfp_status: string;
  trims_status: string;
  buyer: string;
  order_no: string;
  order_key: string;
  design_no: string;
  product: string;
  size: string;
  colour: string;
  qty: number;
  sam: number;
  operators: number;
  prod_per_operator: number;
  target_qty: number;
  remarks: string;
}

export interface FactoryPlanPayload {
  table_ready: boolean;
  total_rows: number;
  units: string[];
  buyers: string[];
  kpis: {
    units: number;
    lines: number;
    rows: number;
    planned_qty: number;
    daily_target: number;
    operators: number;
    yd_ready: number;
    yd_pending: number;
    fdfp_ready: number;
    fdfp_pending: number;
    trims_ready: number;
    trims_pending: number;
  };
  unit_summary: FactoryPlanUnitSummary[];
  rows: FactoryPlanRow[];
}

/** Staff role, saved on the buyer_contacts row. */
export type StaffRole =
  | "admin"
  | "ppc_general_manager"
  | "ppc_senior_manager"
  | "management"
  | "ppc_manager"
  | "ppc_executive"
  | "merchandiser"
  | "buyer"
  | "client"
  | "viewer";

/** Signed-in staff identity: name and role come from buyer_contacts (internal). */
export interface ProfilePayload {
  email: string;
  full_name: string;
  role: StaffRole | "";
  department: string;
  found: boolean;
  source: "contacts" | "registered" | "default" | "local";
}

/** One internal person on the admin page. */
export interface StaffMember {
  id: string;
  contact_name: string;
  email: string;
  department: string;
  role: string;
}

export interface StaffPayload {
  roles: string[];
  people: StaffMember[];
}

/** Shared sidebar order saved for every signed-in user (one database row). */
export interface SidebarOrderPayload {
  groups: string[];
  links: string[];
  updated_at: string | null;
  updated_by: string;
  shared: boolean;
}

export interface MailHealth {
  smtp_configured: boolean;
  mail_configured: boolean;
  sender_email: string;
  has_mail_api_url: boolean;
  has_smtp_host: boolean;
  via: "http_api" | "smtp" | "none";
}

export type TicketPriority = "Low" | "Normal" | "High" | "Urgent";
export type TicketStatus = "Open" | "In Progress" | "Escalated" | "Resolved" | "Closed";

export interface TicketOfficial {
  name: string;
  email: string;
}

export interface TicketMeta {
  departments: string[];
  department_emails: Record<string, string>;
  officials: { email: string; label: string }[];
  mail_configured: boolean;
  sender_email: string;
}

export interface TicketRow {
  ticket_id: string;
  ticket_code: string;
  from_department: string;
  to_department: string;
  department_email: string;
  order_no: string;
  order_key: string;
  buyer: string;
  subject: string;
  details: string;
  priority: TicketPriority;
  status: TicketStatus;
  has_deadline: boolean;
  deadline: string | null;
  deadline_state: "overdue" | "due_soon" | "on_track" | "no_deadline" | "completed";
  tagged_officials: TicketOfficial[];
  created_by: string;
  assigned_to: string;
  created_at: string;
  updated_at: string;
  resolved_at: string | null;
  closed_at: string | null;
  is_open: boolean;
  email_results?: { status: string; recipient: string; error?: string }[];
}

export interface TicketEvent {
  event_id: number;
  ticket_id: string;
  event_type: string;
  actor: string;
  old_value: string;
  new_value: string;
  details: string;
  created_at: string;
}

export interface TicketsPayload {
  table_ready: boolean;
  kpis: {
    total: number;
    open: number;
    in_progress: number;
    escalated: number;
    overdue: number;
    no_deadline: number;
    resolved: number;
  };
  tickets: TicketRow[];
}
