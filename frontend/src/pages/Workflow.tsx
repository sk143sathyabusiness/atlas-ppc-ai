import { useMemo, useState } from "react";
import { Link } from "react-router-dom";

import { useWorkflow } from "../api/hooks";
import {
  EmptyState,
  ErrorNote,
  Loading,
  PageHeader,
  Panel,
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

function matches(node: WorkflowNode, needle: string): boolean {
  if (!needle) return true;
  return (
    node.label.toLowerCase().includes(needle) ||
    (node.detail ?? "").toLowerCase().includes(needle) ||
    node.children.some((child) => matches(child, needle))
  );
}

type NodeProps = {
  node: WorkflowNode;
  depth: number;
  open: Set<string>;
  toggle: (id: string) => void;
  needle: string;
};

function TreeNode({ node, depth, open, toggle, needle }: NodeProps) {
  if (!matches(node, needle)) return null;
  const hasChildren = node.children.length > 0;
  const expanded = hasChildren && (open.has(node.id) || Boolean(needle));
  const tone = TONES[node.tone] ?? TONES.slate;
  const dot = DOTS[node.tone] ?? DOTS.slate;

  return (
    <div className={depth ? "ml-3 border-l border-line pl-4 sm:ml-5 sm:pl-5" : ""}>
      <div className="relative flex flex-wrap items-center gap-2 py-1.5">
        {hasChildren ? (
          <button
            type="button"
            onClick={() => toggle(node.id)}
            aria-expanded={expanded}
            aria-label={`${expanded ? "Collapse" : "Expand"} ${node.label}`}
            className="flex h-5 w-5 shrink-0 items-center justify-center border border-line bg-white font-mono text-[10px] text-slate-600 transition-transform duration-300 [transition-timing-function:cubic-bezier(0.22,1,0.36,1)] hover:border-slate-400"
          >
            {expanded ? "−" : "+"}
          </button>
        ) : (
          <span className="flex h-5 w-5 shrink-0 items-center justify-center">
            <span className={`h-1.5 w-1.5 rounded-full ${dot}`} />
          </span>
        )}
        <button
          type="button"
          onClick={() => hasChildren && toggle(node.id)}
          className={`flex flex-wrap items-center gap-2 border px-3 py-1.5 text-left text-xs font-semibold transition-transform duration-300 [transition-timing-function:cubic-bezier(0.22,1,0.36,1)] hover:-translate-y-0.5 ${tone}`}
        >
          <span>{node.label}</span>
          {node.metric ? (
            <span className="num border-l border-current/20 pl-2 text-[11px] opacity-80">
              {node.metric}
            </span>
          ) : null}
          {node.completion !== undefined ? (
            <span className="num text-[10px] opacity-70">{node.completion}%</span>
          ) : null}
        </button>
        {node.detail ? (
          <span className="text-[11px] text-slate-500">{node.detail}</span>
        ) : null}
        {node.route ? (
          <Link
            to={node.route}
            className="text-[11px] font-medium text-sky-700 underline decoration-sky-300 underline-offset-2 hover:text-sky-900"
          >
            Open →
          </Link>
        ) : null}
      </div>
      {expanded ? (
        <div className="animate-[tree-in_0.35s_cubic-bezier(0.16,1,0.3,1)_both]">
          {node.children.map((child) => (
            <TreeNode
              key={child.id}
              node={child}
              depth={depth + 1}
              open={open}
              toggle={toggle}
              needle={needle}
            />
          ))}
        </div>
      ) : null}
    </div>
  );
}

export default function Workflow() {
  const workflow = useWorkflow();
  const [open, setOpen] = useState<Set<string>>(
    () => new Set(["production", "yarn", "dye", "cut", "shipping"]),
  );
  const [search, setSearch] = useState("");
  const needle = search.trim().toLowerCase();

  const tree = workflow.data?.root;
  const summary = useMemo(() => {
    if (!tree) return null;
    return `${tree.children.length} stages · ${tree.children.reduce(
      (count, node) => count + node.children.length,
      0,
    )} nested topics`;
  }, [tree]);

  function toggle(id: string) {
    setOpen((current) => {
      const next = new Set(current);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  }

  return (
    <>
      <PageHeader
        title="Production workflow"
        subtitle="Yarn buying to cut to pack and shipping, as a live hierarchical map."
      />
      <div className="grid gap-3 xl:grid-cols-[minmax(0,1fr)_260px]">
        <Panel
          title="Workflow tree"
          subtitle={summary ?? "Loading the production map"}
          actions={
            <div className="flex items-center gap-2">
              <input
                aria-label="Find a workflow topic"
                value={search}
                onChange={(event) => setSearch(event.target.value)}
                placeholder="Find a topic"
                className="field w-36 sm:w-52"
              />
              <button
                type="button"
                className="btn-ghost"
                onClick={() =>
                  setOpen(
                    open.size ? new Set() : new Set(["production", "yarn", "dye", "greige", "fdfp", "cut", "shipping"]),
                  )
                }
              >
                {open.size ? "Collapse" : "Expand"}
              </button>
            </div>
          }
        >
          {workflow.isLoading ? (
            <Loading label="Building workflow" />
          ) : workflow.error ? (
            <ErrorNote error={workflow.error} />
          ) : !tree ? (
            <EmptyState title="No workflow data" hint="Run the cache warmer after an upload." />
          ) : (
            <div className="max-h-[70vh] overflow-auto py-2 pr-1">
              <TreeNode node={tree} depth={0} open={open} toggle={toggle} needle={needle} />
              {needle && !matches(tree, needle) ? (
                <p className="py-6 text-xs text-slate-500">No topics match “{search}”.</p>
              ) : null}
            </div>
          )}
        </Panel>

        <Panel title="How to read this" subtitle="Three levels of detail">
          <ol className="space-y-3 text-xs text-slate-600">
            <li>
              <span className="font-semibold text-ink">Stages</span> are the top-level
              route from yarn buying to shipping. Figures come from the live dashboard.
            </li>
            <li>
              <span className="font-semibold text-ink">Topics</span> expand a stage into
              the work that has to happen before the next stage can start.
            </li>
            <li>
              <span className="font-semibold text-ink">Details</span> describe checks and
              hand-offs; Open links jump to the live stage or order views.
            </li>
          </ol>
          <p className="mt-4 border-t border-line pt-3 text-[11px] text-slate-500">
            Buyers and clients can follow the tree without editing data. Merchandisers and
            coordinators can open the linked views.
          </p>
        </Panel>
      </div>
    </>
  );
}
