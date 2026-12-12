import { useDeferredValue, useMemo, useState } from "react";
import { Link } from "react-router-dom";

import { useWorkflow, useWorkflowPos } from "../api/hooks";
import {
  EmptyState,
  ErrorNote,
  Loading,
  PageHeader,
  Panel,
  RefreshButton,
} from "../components/ui";
import type { WorkflowNode, WorkflowTone } from "../lib/types";

const TONES: Record<WorkflowTone, string> = {
  ink: "border-ink bg-ink text-white",
  sky: "border-sky-200 bg-sky-50 text-sky-800",
  indigo: "border-indigo-200 bg-indigo-50 text-indigo-800",
  violet: "border-violet-200 bg-violet-50 text-violet-800",
  amber: "border-amber-200 bg-amber-50 text-amber-800",
  emerald: "border-emerald-200 bg-emerald-50 text-emerald-800",
  rose: "border-rose-200 bg-rose-50 text-rose-800",
  slate: "border-slate-300 bg-slate-100 text-slate-700",
};

const DOTS: Record<WorkflowTone, string> = {
  ink: "bg-white",
  sky: "bg-sky-500",
  indigo: "bg-indigo-500",
  violet: "bg-violet-500",
  amber: "bg-amber-500",
  emerald: "bg-emerald-500",
  rose: "bg-rose-500",
  slate: "bg-slate-500",
};

const STAGE_LABELS: Record<string, string> = {
  yarn: "Yarn buying",
  dye: "Dyeing",
  weave: "Weaving / washing",
  greige: "Greige",
  fdfp: "FDFP",
  cut: "Cut to pack",
  shipping: "Shipping",
  all: "All stages",
};

function matches(node: WorkflowNode, needle: string): boolean {
  if (!needle) return true;
  return (
    node.label.toLowerCase().includes(needle) ||
    (node.detail ?? "").toLowerCase().includes(needle) ||
    node.children.some((child) => matches(child, needle))
  );
}

function CompletionBar({ value }: { value: number }) {
  return (
    <span className="block h-1 w-full bg-black/10">
      <span
        className="block h-full w-full origin-left bg-current opacity-70 transition-transform duration-300 ease-micro"
        style={{ transform: `scaleX(${Math.max(0, Math.min(100, value)) / 100})` }}
      />
    </span>
  );
}

function Topic({ node, needle }: { node: WorkflowNode; needle: string }) {
  if (!matches(node, needle)) return null;
  const dot = DOTS[node.tone] ?? DOTS.slate;
  return (
    <div className="flex flex-wrap items-center gap-2 border-l border-line py-1 pl-3">
      <span className={`h-1.5 w-1.5 shrink-0 rounded-full ${dot}`} />
      <span className="text-[11px] font-medium text-slate-700">{node.label}</span>
      {node.metric ? (
        <span className="num text-[10px] text-slate-500">{node.metric}</span>
      ) : null}
      {node.detail ? (
        <span className="text-[10px] text-slate-400">{node.detail}</span>
      ) : null}
      {node.route ? (
        <Link
          to={node.route}
          className="text-[10px] font-medium text-sky-700 underline decoration-sky-300 underline-offset-2 hover:text-sky-900"
        >
          Open →
        </Link>
      ) : null}
    </div>
  );
}

type BranchProps = {
  node: WorkflowNode;
  selected: boolean;
  highlighted: boolean;
  open: Set<string>;
  toggle: (id: string) => void;
  select: (id: string) => void;
  needle: string;
};

function StageBranch({
  node,
  selected,
  highlighted,
  open,
  toggle,
  select,
  needle,
}: BranchProps) {
  const hasChildren = node.children.length > 0;
  const expanded = hasChildren && (open.has(node.id) || Boolean(needle));
  const completion = node.completion ?? 0;
  const active = selected || highlighted;
  const activeLine = active ? "border-amber-500" : "border-line";

  return (
    <div className="relative pl-8">
      <span className={`absolute -left-8 top-9 w-8 border-t-2 ${activeLine}`} />
      <div className="flex items-start gap-3">
        <button
          type="button"
          onClick={() => select(node.id)}
          aria-pressed={selected}
          className={`w-56 shrink-0 border-2 px-3 py-2 text-left transition-[transform,border-color,box-shadow] duration-300 ease-micro hover:-translate-y-0.5 ${TONES[node.tone] ?? TONES.slate} ${
            selected ? "shadow-card ring-2 ring-amber-400 ring-offset-1" : ""
          } ${
            highlighted && !selected
              ? "shadow-card ring-2 ring-emerald-500 ring-offset-1"
              : ""
          }`}
        >
          <span className="flex items-baseline justify-between gap-2">
            <span className="text-[10px] font-semibold uppercase tracking-[0.12em] opacity-70">
              stage
            </span>
            <span className="num text-base font-semibold">{completion}%</span>
          </span>
          <span className="mt-0.5 block text-sm font-semibold">{node.label}</span>
          <span className="mt-1.5 block">
            <CompletionBar value={completion} />
          </span>
          <span className="num mt-1 block text-[10px] opacity-80">
            {node.metric} ordered · {node.detail}
          </span>
          {highlighted ? (
            <span className="mt-1 block text-[10px] font-semibold">This PO is here</span>
          ) : null}
        </button>
        <div className="flex w-52 flex-col gap-1">
          {hasChildren ? (
            <button
              type="button"
              onClick={() => toggle(node.id)}
              aria-expanded={expanded}
              aria-label={`${expanded ? "Collapse" : "Expand"} ${node.label} topics`}
              className="flex h-6 w-6 items-center justify-center border border-line bg-white font-mono text-[11px] text-slate-600 transition-colors duration-200 ease-micro hover:border-slate-400"
            >
              {expanded ? "−" : "+"}
            </button>
          ) : null}
          {expanded ? (
            <div className="animate-[tree-in_0.35s_cubic-bezier(0.16,1,0.3,1)_both] pl-1">
              {node.children.map((child) => (
                <Topic key={child.id} node={child} needle={needle} />
              ))}
            </div>
          ) : null}
        </div>
      </div>
    </div>
  );
}

export default function Workflow() {
  const workflow = useWorkflow();
  const [open, setOpen] = useState<Set<string>>(() => new Set(["dye", "cut"]));
  const [search, setSearch] = useState("");
  const [selectedStage, setSelectedStage] = useState<string | null>(null);
  const [poKey, setPoKey] = useState("");
  const deferredSearch = useDeferredValue(search);
  const needle = deferredSearch.trim().toLowerCase();

  const allPos = useWorkflowPos("all");
  const stagePos = useWorkflowPos(selectedStage);

  const selectedPo = useMemo(
    () => allPos.data?.orders.find((order) => order.order_key === poKey) ?? null,
    [allPos.data, poKey],
  );
  const tree = workflow.data?.root;
  const stages = useMemo(
    () => (tree?.children ?? []).filter((node) => matches(node, needle)),
    [tree, needle],
  );
  const summary = useMemo(() => {
    if (!tree) return null;
    return `${tree.children.length} stages · ${tree.children.reduce(
      (count, node) => count + node.children.length,
      0,
    )} process checkpoints`;
  }, [tree]);

  function toggle(id: string) {
    setOpen((current) => {
      const next = new Set(current);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  }

  function selectStage(id: string) {
    setSelectedStage((current) => (current === id ? null : id));
    setPoKey("");
  }

  function pickOrder(key: string) {
    setPoKey(key);
    const order = allPos.data?.orders.find((item) => item.order_key === key);
    if (order) setSelectedStage(order.current_stage);
  }

  const pos = stagePos.data;
  const orders = selectedPo ? [selectedPo] : (pos?.orders ?? []);

  return (
    <>
      <PageHeader
        title="Production workflow"
        subtitle="Follow the flow from yarn buying to shipping, and open the POs at each stage."
        step="stages"
        source="stage ledgers, pre-computed into the workflow cache"
        actions={
          <div className="flex flex-wrap items-center gap-2">
            <label className="flex items-center gap-2 text-[11px] text-slate-500">
              PO
              <select
                aria-label="Find a purchase order"
                value={poKey}
                onChange={(event) => pickOrder(event.target.value)}
                disabled={!allPos.data?.orders.length}
                className="field w-64"
              >
                <option value="">Select a purchase order</option>
                {(allPos.data?.orders ?? []).map((order) => (
                  <option key={order.order_key} value={order.order_key}>
                    {order.order_no} · {order.buyer} · flow {order.completion_pct}%
                  </option>
                ))}
              </select>
            </label>
            <input
              aria-label="Find a workflow topic"
              value={search}
              onChange={(event) => setSearch(event.target.value)}
              placeholder="Find a topic"
              className="field w-40"
            />
            <button
              type="button"
              className="btn-ghost"
              onClick={() =>
                setOpen(
                  open.size
                    ? new Set()
                    : new Set(["yarn", "dye", "weave", "greige", "fdfp", "cut", "shipping"]),
                )
              }
            >
              {open.size ? "Collapse" : "Expand"}
            </button>
            <RefreshButton onRefresh={() => void workflow.refetch()} />
          </div>
        }
      />

      <div className="grid gap-3 xl:grid-cols-[minmax(0,1fr)_380px]">
        <Panel
          title="Workflow branches"
          subtitle={summary ?? "Loading the production map"}
          actions={
            <span className="text-[10px] text-slate-400">
              Select a stage to see its POs
            </span>
          }
        >
          {workflow.isLoading ? (
            <Loading label="Building workflow" />
          ) : workflow.error ? (
            <ErrorNote error={workflow.error} />
          ) : !tree ? (
            <EmptyState title="No workflow data" hint="Run the cache warmer after an upload." />
          ) : stages.length === 0 ? (
            <EmptyState title="No topics match" hint={`Nothing found for “${search}”.`} />
          ) : (
            <div className="overflow-x-auto pb-3">
              <div className="flex min-w-max items-stretch">
                <div className="flex shrink-0 items-center pr-8">
                  <div className="w-44 border-2 border-ink bg-ink px-3 py-3 text-white">
                    <p className="text-[10px] uppercase tracking-[0.12em] opacity-70">root</p>
                    <p className="mt-0.5 text-sm font-semibold">{tree.label}</p>
                    <p className="mt-1 text-[10px] opacity-80">{tree.detail}</p>
                    <p className="num mt-2 text-[10px] opacity-80">
                      {(allPos.data?.orders ?? []).length} POs in flow
                    </p>
                  </div>
                  <span className="w-8 border-t-2 border-line" />
                </div>
                <div className="flex flex-col gap-4 border-l-2 border-line py-1 pl-8">
                  {stages.map((stage) => (
                    <StageBranch
                      key={stage.id}
                      node={stage}
                      selected={selectedStage === stage.id}
                      highlighted={selectedPo?.current_stage === stage.id}
                      open={open}
                      toggle={toggle}
                      select={selectStage}
                      needle={needle}
                    />
                  ))}
                </div>
              </div>
            </div>
          )}
        </Panel>

        <Panel
          title="Purchase orders"
          subtitle={
            selectedPo
              ? `${selectedPo.order_no} · ${selectedPo.current_stage_label}`
              : selectedStage
                ? `${STAGE_LABELS[selectedStage] ?? selectedStage} · ${orders.length} POs`
                : "Select a stage or a PO"
          }
          actions={
            selectedStage || poKey ? (
              <button
                type="button"
                className="text-[11px] font-semibold text-sky-700 hover:text-sky-900"
                onClick={() => {
                  setSelectedStage(null);
                  setPoKey("");
                }}
              >
                Clear
              </button>
            ) : null
          }
        >
          {selectedPo ? (
            <div className="mb-3 border border-line bg-slate-50 px-3 py-2">
              <p className="text-[11px] font-semibold text-ink">
                {selectedPo.order_no} · {selectedPo.buyer}
              </p>
              <p className="mt-1 text-[11px] text-slate-600">
                Currently at <span className="font-semibold">{selectedPo.current_stage_label}</span>
              </p>
              <div className="mt-2 flex items-center gap-2">
                <span className="w-24 shrink-0">
                  <CompletionBar value={selectedPo.completion_pct} />
                </span>
                <span className="num text-xs font-semibold text-ink">
                  {selectedPo.completion_pct}% flow · {selectedPo.shipment_pct}% shipped
                </span>
              </div>
            </div>
          ) : null}

          {!selectedStage ? (
            <EmptyState
              title="No stage selected"
              hint="Click a stage in the branching diagram to see the POs in that flow."
            />
          ) : stagePos.isLoading ? (
            <Loading label="Loading POs" />
          ) : pos?.stale ? (
            <EmptyState
              title="PO progress not warmed yet"
              hint={pos.hint ?? "Run scripts/warm_redis.py to precompute PO progress."}
            />
          ) : orders.length === 0 ? (
            <EmptyState
              title="No POs at this stage"
              hint="Upload a master workbook, then warm the cache to refresh PO progress."
            />
          ) : (
            <div className="max-h-[60vh] overflow-auto">
              <table className="w-full border-collapse text-left text-[11px]">
                <thead className="sticky top-0 bg-white text-[10px] uppercase tracking-[0.08em] text-slate-500">
                  <tr className="border-b border-line">
                    <th className="py-1.5 pr-2 font-semibold">PO</th>
                    <th className="py-1.5 pr-2 font-semibold">Buyer</th>
                    <th className="py-1.5 pr-2 font-semibold">At</th>
                    <th className="py-1.5 pr-2 text-right font-semibold">Stage</th>
                    <th className="py-1.5 pr-2 text-right font-semibold">Flow</th>
                    <th className="py-1.5 text-right font-semibold">Ship</th>
                  </tr>
                </thead>
                <tbody>
                  {orders.map((order) => (
                    <tr
                      key={order.order_key}
                      className={`border-b border-line/70 ${
                        order.order_key === poKey ? "bg-emerald-50" : ""
                      }`}
                    >
                      <td className="py-2 pr-2 font-medium text-ink">{order.order_no}</td>
                      <td className="py-2 pr-2 text-slate-600">{order.buyer}</td>
                      <td className="py-2 pr-2 text-slate-500">
                        {STAGE_LABELS[order.current_stage] ?? order.current_stage}
                      </td>
                      <td className="num py-2 pr-2 text-right text-ink">
                        {selectedPo ? order.completion_pct : (order.stage_completion_pct ?? 0)}%
                      </td>
                      <td className="num py-2 pr-2 text-right text-ink">{order.completion_pct}%</td>
                      <td className="num py-2 text-right text-ink">{order.shipment_pct}%</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Panel>
      </div>
    </>
  );
}
