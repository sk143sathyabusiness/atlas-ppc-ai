import { lazy, Suspense, useMemo, useState, type FormEvent } from "react";

import { api } from "../api/client";
import { useCompleteTask, useCreateTask, useOrders, useTaskSummary, useTasks } from "../api/hooks";
import { useAuth } from "../auth/AuthContext";
import {
  AlertBanner,
  EmptyState,
  ErrorNote,
  KpiCard,
  Loading,
  PageHeader,
  Panel,
  Pill,
  RefreshButton,
  Skeleton,
} from "../components/ui";
import { formatDate, formatDateTime, formatQty } from "../lib/format";
import { taskPrediction } from "../lib/insights";
import type { Task } from "../lib/types";

const TnaOverdueChart = lazy(() => import("./TnaOverdueChart"));

const PROCESSES = [
  "YARN",
  "YD IN",
  "YD OSD",
  "YD WVG IN",
  "YDWVG OSW",
  "GREIGE",
  "FDFP APM",
  "FDFP OUTSIDE",
  "OTHER PROCESS",
  "CUT TO PACK BY LOCATION WISE",
];

const QUICK_TASKS = [
  "Confirm delivery date",
  "Share revised plan",
  "Clear pending quantity",
  "Send quality report",
];

function nextDay(): string {
  const date = new Date();
  date.setDate(date.getDate() + 1);
  return date.toISOString().slice(0, 10);
}

function priorityTone(priority: Task["priority"]) {
  if (priority === "Critical" || priority === "High") return "bad" as const;
  if (priority === "Low") return "neutral" as const;
  return "warn" as const;
}

export default function Tna() {
  const { actor } = useAuth();
  const [status, setStatus] = useState<"Pending" | "Completed" | "">("Pending");
  const [process, setProcess] = useState("");
  const [orderNo, setOrderNo] = useState("");
  const [assignedTo, setAssignedTo] = useState("YARN");
  const [title, setTitle] = useState("");
  const [dueDate, setDueDate] = useState(nextDay);
  const [context, setContext] = useState<{
    key: string;
    buyer: string;
    design: string;
  } | null>(null);
  const [lookupNote, setLookupNote] = useState("");

  const summary = useTaskSummary();
  const tasks = useTasks({ status: status || undefined, process: process || undefined });
  const recentOrders = useOrders({ page_size: 30 });
  const createTask = useCreateTask();
  const completeTask = useCompleteTask();

  async function lookupOrder(value: string) {
    const key = value.trim();
    if (!key) {
      setContext(null);
      setLookupNote("");
      return;
    }
    setLookupNote("Looking up order...");
    try {
      const detail = await api.order(key);
      setContext({
        key,
        buyer: detail.buyer,
        design: detail.skus[0]?.design_no ?? "",
      });
      setLookupNote(
        `Matched ${detail.order_no || key} · ${detail.buyer || "no buyer"} · ${
          detail.skus.length
        } SKU(s)`,
      );
    } catch {
      setContext(null);
      setLookupNote("Order not found in the master file. The task will still be saved.");
    }
  }

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (!orderNo.trim() || !title.trim()) return;

    const key = orderNo.trim();
    // Ignore a lookup for a different order: the user may have typed a new
    // order number and clicked Raise before the blur handler finished.
    const matched = context?.key === key ? context : null;
    let buyer = matched?.buyer ?? "";
    let design = matched?.design ?? "";
    if (!matched) {
      try {
        const detail = await api.order(key);
        buyer = detail.buyer;
        design = detail.skus[0]?.design_no ?? "";
      } catch {
        /* the task can still be raised for an order outside the master file */
      }
    }

    createTask.mutate(
      {
        order_no: key,
        design_no: design,
        buyer,
        source_process: "",
        assigned_process: assignedTo,
        created_by_process: actor,
        task_type: "Follow up",
        title: title.trim(),
        details: "",
        priority: "Normal",
        due_at: new Date(`${dueDate}T09:00:00`).toISOString(),
      },
      {
        onSuccess: () => {
          setTitle("");
          setLookupNote("");
        },
      },
    );
  }

  function complete(task: Task) {
    completeTask.mutate({
      taskId: task.task_id,
      completed_by_process: actor,
      completion_notes: "",
    });
  }

  const mostOverdue = useMemo(() => {
    const overdue = (tasks.data ?? []).filter(
      (task) => task.status === "Pending" && task.is_overdue,
    );
    overdue.sort((a, b) => (b.days_overdue ?? 0) - (a.days_overdue ?? 0));
    return overdue[0] ?? null;
  }, [tasks.data]);

  return (
    <>
      <PageHeader
        title="TNA"
        subtitle="Raise a follow-up in four fields. Completion is one click and records your login."
        step="tna"
        source="TNA task history, written back with your login"
        actions={
          <RefreshButton
            onRefresh={() => {
              void summary.refetch();
              void tasks.refetch();
            }}
          />
        }
      />

      <div className="grid grid-cols-2 gap-2 lg:grid-cols-4">
        <KpiCard label="Pending" value={formatQty(summary.data?.pending)} hint="Open actions" />
        <KpiCard
          label="Overdue"
          value={formatQty(summary.data?.overdue)}
          hint="Past due date"
          tone={(summary.data?.overdue ?? 0) > 0 ? "bad" : "good"}
        />
        <KpiCard label="Completed" value={formatQty(summary.data?.completed)} tone="good" />
        <KpiCard label="All tasks" value={formatQty(summary.data?.total)} />
      </div>

      {mostOverdue ? (
        <div className="mt-3">
          <AlertBanner
            tone="bad"
            title={`Highest issue · most overdue task on ${mostOverdue.order_no || "order"} (${mostOverdue.days_overdue ?? 0}d late)`}
          >
            {mostOverdue.title} · assigned to {mostOverdue.assigned_process} · due {formatDate(mostOverdue.due_at)}
          </AlertBanner>
        </div>
      ) : null}

      {(tasks.data ?? []).length > 0 ? (
        <Panel
          className="mt-3"
          title="Loaded tasks by process"
          subtitle="Overdue (delayed) + pending + completed, stacked"
        >
          <Suspense fallback={<Skeleton className="h-56 rounded-panel" />}>
            <TnaOverdueChart tasks={tasks.data ?? []} />
          </Suspense>
        </Panel>
      ) : null}

      <Panel className="mt-3" title="Raise task" subtitle="Order, assignee, action, due date">
        <form onSubmit={submit}>
          <div className="grid gap-2 lg:grid-cols-[minmax(150px,1fr)_160px_minmax(220px,1.6fr)_140px_auto]">
            <label className="block">
              <span className="label">Order no</span>
              <input
                className="field font-mono"
                list="recent-orders"
                value={orderNo}
                onChange={(event) => setOrderNo(event.target.value)}
                onBlur={(event) => void lookupOrder(event.target.value)}
                placeholder="39-1234"
                required
              />
              <datalist id="recent-orders">
                {(recentOrders.data?.items ?? []).map((order) => (
                  <option key={order.order_key} value={order.order_no} />
                ))}
              </datalist>
              {recentOrders.isError ? (
                <span className="mt-1 block text-[11px] text-slate-500">
                  Order suggestions unavailable
                </span>
              ) : null}
            </label>
            <label className="block">
              <span className="label">Assign to</span>
              <select
                className="field"
                value={assignedTo}
                onChange={(event) => setAssignedTo(event.target.value)}
                required
              >
                {PROCESSES.map((name) => (
                  <option key={name} value={name}>
                    {name}
                  </option>
                ))}
              </select>
            </label>
            <label className="block">
              <span className="label">What needs to happen</span>
              <input
                className="field"
                value={title}
                onChange={(event) => setTitle(event.target.value)}
                placeholder="Confirm delivery date"
                required
              />
            </label>
            <label className="block">
              <span className="label">Due</span>
              <input
                type="date"
                className="field font-mono"
                value={dueDate}
                onChange={(event) => setDueDate(event.target.value)}
                required
              />
            </label>
            <div className="flex items-end">
              <button
                type="submit"
                className="btn-primary h-[34px] w-full"
                disabled={createTask.isPending || !orderNo.trim() || !title.trim()}
              >
                {createTask.isPending ? "Saving..." : "Raise"}
              </button>
            </div>
          </div>

          <div className="mt-2 flex flex-wrap items-center gap-1.5">
            {QUICK_TASKS.map((item) => (
              <button
                key={item}
                type="button"
                className="chip transition-colors duration-200 hover:border-accent/50 hover:text-accent"
                onClick={() => setTitle(item)}
              >
                {item}
              </button>
            ))}
            <span className="ml-auto font-mono text-[10px] text-slate-500">
              raised by {actor}
            </span>
          </div>

          {lookupNote ? (
            <p role="status" aria-live="polite" className="mt-1.5 text-[11px] text-slate-500">
              {lookupNote}
            </p>
          ) : null}
          {createTask.error ? (
            <div className="mt-2">
              <ErrorNote error={createTask.error} />
            </div>
          ) : null}
        </form>
      </Panel>

      <Panel
        className="mt-3"
        flush
        title="Tasks"
        subtitle={tasks.data ? `${formatQty(tasks.data.length)} shown` : "loading"}
        actions={
          <div className="flex flex-wrap items-center gap-2">
            <select
              className="field w-auto py-1 text-xs"
              value={process}
              onChange={(event) => setProcess(event.target.value)}
              aria-label="Filter by process"
            >
              <option value="">All processes</option>
              {PROCESSES.map((name) => (
                <option key={name} value={name}>
                  {name}
                </option>
              ))}
            </select>
            <div className="seg" role="group" aria-label="Filter by status">
              {(["Pending", "Completed", ""] as const).map((value) => (
                <button
                  key={value || "all"}
                  type="button"
                  className="seg-btn"
                  aria-pressed={status === value}
                  onClick={() => setStatus(value)}
                >
                  {value || "All"}
                </button>
              ))}
            </div>
          </div>
        }
      >
        {completeTask.error ? (
          <div className="px-3 pt-3">
            <ErrorNote error={completeTask.error} />
          </div>
        ) : null}
        {tasks.isLoading ? (
          <div className="px-3">
            <Loading label="Loading tasks" />
          </div>
        ) : tasks.error ? (
          <div className="p-3">
            <ErrorNote error={tasks.error} onRetry={() => void tasks.refetch()} />
          </div>
        ) : (tasks.data ?? []).length === 0 ? (
          <div className="p-3">
            <EmptyState
              title="No tasks in this view"
              hint="Change the filters, or raise a task above."
              action={
                <button
                  type="button"
                  className="btn-secondary"
                  onClick={() => {
                    setStatus("");
                    setProcess("");
                  }}
                >
                  Clear filters
                </button>
              }
            />
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="table-base">
              <thead>
                <tr>
                  <th>Task</th>
                  <th>Order / design</th>
                  <th>From → to</th>
                  <th>Priority</th>
                  <th>Due</th>
                  <th>Status</th>
                  <th className="text-right">Action</th>
                </tr>
              </thead>
              <tbody>
                {tasks.data?.map((task) => (
                  <tr key={task.task_id}>
                    <td className="max-w-[300px]">
                      <p className="font-medium text-slate-800">{task.title}</p>
                      <p className="text-[11px] text-slate-500">{task.task_type}</p>
                    </td>
                    <td>
                      <p className="font-mono text-[11px] font-semibold">
                        {task.order_no || "-"}
                      </p>
                      <p className="text-[11px] text-slate-500">{task.design_no || "-"}</p>
                    </td>
                    <td className="text-[11px]">
                      <p className="text-slate-500">{task.source_process || "-"}</p>
                      <p className="font-semibold text-slate-700">{task.assigned_process}</p>
                    </td>
                    <td>
                      <Pill tone={priorityTone(task.priority)}>{task.priority}</Pill>
                    </td>
                    <td className="whitespace-nowrap text-xs">
                      {formatDate(task.due_at)}
                      {task.is_overdue ? (
                        <p className="font-mono text-[10px] text-rose-600">
                          {task.days_overdue}d late
                        </p>
                      ) : null}
                      {taskPrediction(task) ? (
                        <p className="mt-1">
                          <Pill tone={taskPrediction(task)!.tone}>{taskPrediction(task)!.label}</Pill>
                        </p>
                      ) : null}
                    </td>
                    <td>
                      <Pill
                        tone={
                          task.status === "Completed"
                            ? "good"
                            : task.is_overdue
                              ? "bad"
                              : "warn"
                        }
                      >
                        {task.status}
                      </Pill>
                      {task.completed_at ? (
                        <p className="mt-0.5 text-[10px] text-slate-500">
                          {formatDateTime(task.completed_at)}
                        </p>
                      ) : null}
                    </td>
                    <td className="text-right">
                      {task.status === "Pending" ? (
                        <button
                          type="button"
                          className="btn-secondary px-2 py-0.5 text-[11px]"
                          disabled={completeTask.isPending}
                          onClick={() => complete(task)}
                        >
                          Complete
                        </button>
                      ) : (
                        <span className="text-[11px] text-slate-500">done</span>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Panel>
    </>
  );
}
