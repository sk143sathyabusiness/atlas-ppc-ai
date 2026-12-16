import { useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";

import { useDashboard, useOrders, useBuyers } from "../api/hooks";
import type { BuyerRow, OrderRow } from "../lib/types";

interface CommandItem {
  id: string;
  label: string;
  description?: string;
  category: "orders" | "buyers" | "pages" | "actions";
  action: () => void;
  shortcut?: string;
}

const PAGE_COMMANDS: CommandItem[] = [
  {
    id: "overview",
    label: "Overview",
    description: "KPIs, watchlist, stage completion",
    category: "pages",
    shortcut: "G O",
    action: () => {},
  },
  {
    id: "orders",
    label: "Orders",
    description: "Search and filter all orders",
    category: "pages",
    shortcut: "G R",
    action: () => {},
  },
  {
    id: "stages",
    label: "Stages",
    description: "Yarn, YD, Greige, FDFP, Cut-to-pack progress",
    category: "pages",
    shortcut: "G S",
    action: () => {},
  },
  {
    id: "tna",
    label: "TNA Workspace",
    description: "Tasks, commitments, timeline per order/design/process",
    category: "pages",
    shortcut: "G T",
    action: () => {},
  },
  {
    id: "factory-plan",
    label: "Factory Plan",
    description: "Line-level production scheduling",
    category: "pages",
    shortcut: "G F",
    action: () => {},
  },
  {
    id: "uploads",
    label: "Uploads",
    description: "Ingest master plan and process status workbooks",
    category: "pages",
    shortcut: "G U",
    action: () => {},
  },
  {
    id: "tickets",
    label: "Tickets",
    description: "Cross-department queries and escalations",
    category: "pages",
    shortcut: "G K",
    action: () => {},
  },
  {
    id: "workflow",
    label: "Workflow",
    description: "Process flow and stage positions",
    category: "pages",
    shortcut: "G W",
    action: () => {},
  },
  {
    id: "contacts",
    label: "Contacts",
    description: "Buyer contacts and share links",
    category: "pages",
    shortcut: "G C",
    action: () => {},
  },
];

export default function CommandPalette() {
  const navigate = useNavigate();
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState("");
  const [selectedIndex, setSelectedIndex] = useState(0);
  const inputRef = useRef<HTMLInputElement>(null);

  const dashboard = useDashboard();
  const buyers = useBuyers();

  // Fetch orders for search (first 100)
  const orders = useOrders({ page: 1, page_size: 100 });

  useEffect(() => {
    const handleGlobalKeyDown = (event: KeyboardEvent) => {
      if ((event.metaKey || event.ctrlKey) && event.key === "k") {
        event.preventDefault();
        setOpen(!open);
        setQuery("");
        setSelectedIndex(0);
      }
      if (event.key === "Escape") {
        setOpen(false);
      }
    };
    window.addEventListener("keydown", handleGlobalKeyDown);
    return () => window.removeEventListener("keydown", handleGlobalKeyDown);
  }, [open]);

  useEffect(() => {
    if (open) {
      setTimeout(() => inputRef.current?.focus(), 0);
    }
  }, [open]);

  const allItems = (() => {
    const items: CommandItem[] = [];

    // Pages
    PAGE_COMMANDS.forEach((cmd) => {
      items.push({
        ...cmd,
        action: () => navigate(cmd.id === "overview" ? "/" : `/${cmd.id}`),
      });
    });

    // Orders
    if (orders.data?.items) {
      orders.data.items.forEach((order: OrderRow) => {
        items.push({
          id: `order-${order.order_key}`,
          label: order.order_no || order.order_key,
          description: `${order.buyer} · ${order.processes.join(", ")} · PO: ${order.po_qty?.toLocaleString()}`,
          category: "orders",
          action: () => navigate(`/orders/${encodeURIComponent(order.order_key)}`),
        });
      });
    }

    // Buyers
    if (buyers.data) {
      buyers.data.forEach((buyer: BuyerRow) => {
        items.push({
          id: `buyer-${buyer.buyer}`,
          label: buyer.buyer,
          description: `${buyer.orders} orders · ${buyer.qty?.toLocaleString()} PO qty`,
          category: "buyers",
          action: () => {
            navigate("/orders");
            // Could add URL param for buyer filter
          },
        });
      });
    }

    // Actions from dashboard
    if (dashboard.data) {
      const d = dashboard.data;
      if (d.overview.overdue_orders > 0) {
        items.push({
          id: "action-overdue",
          label: "View overdue orders",
          description: `${d.overview.overdue_orders} orders past ex-factory with open balance`,
          category: "actions",
          shortcut: "⌘⇧O",
          action: () => {
            navigate("/orders");
            // Could filter to overdue
          },
        });
      }
      if (d.overview.open_tasks > 0) {
        items.push({
          id: "action-tna",
          label: "Open TNA tasks",
          description: `${d.overview.open_tasks} pending tasks (${d.overview.overdue_tasks} overdue)`,
          category: "actions",
          shortcut: "⌘⇧T",
          action: () => navigate("/tna"),
        });
      }
    }

    return items;
  })();

  const filteredItems = allItems
    .filter((item) => {
      if (!query.trim()) return true;
      const q = query.toLowerCase();
      return (
        item.label.toLowerCase().includes(q) ||
        item.description?.toLowerCase().includes(q) ||
        item.category.includes(q)
      );
    })
    .slice(0, 20);

  const handleInputKeyDown = (event: React.KeyboardEvent<HTMLInputElement>) => {
    if (event.key === "ArrowDown") {
      event.preventDefault();
      setSelectedIndex((i) => Math.min(i + 1, filteredItems.length - 1));
    } else if (event.key === "ArrowUp") {
      event.preventDefault();
      setSelectedIndex((i) => Math.max(i - 1, 0));
    } else if (event.key === "Enter") {
      event.preventDefault();
      const item = filteredItems[selectedIndex];
      if (item) {
        item.action();
        setOpen(false);
      }
    } else if (event.key === "Escape") {
      setOpen(false);
    }
  };

  if (!open) return null;

  return (
    <div className="fixed inset-0 z-50 flex items-start justify-center pt-16">
      <div className="absolute inset-0 bg-black/30" onClick={() => setOpen(false)} />
      <div className="relative w-full max-w-2xl bg-white border border-line shadow-xl rounded-lg overflow-hidden">
        <div className="flex items-center gap-2 border-b border-line px-4 py-3 bg-slate-50">
          <kbd className="font-mono text-[10px] px-1.5 py-0.5 bg-white border border-line rounded">
            ⌘K
          </kbd>
          <input
            ref={inputRef}
            type="text"
            className="flex-1 bg-transparent outline-none text-base font-mono text-slate-900 placeholder-slate-400"
            placeholder="Type to search orders, buyers, pages…"
            value={query}
            onChange={(event) => {
              setQuery(event.target.value);
              setSelectedIndex(0);
            }}
            onKeyDown={handleInputKeyDown}
            autoFocus
          />
          <kbd className="font-mono text-[10px] px-1.5 py-0.5 bg-white border border-line rounded text-slate-500">
            Esc
          </kbd>
        </div>

        <div className="max-h-[60vh] overflow-y-auto">
          {filteredItems.length === 0 ? (
            <div className="p-4 text-center text-slate-500">
              No matches for "{query}"
            </div>
          ) : (
            <ul className="divide-y divide-line">
              {filteredItems.map((item, index) => (
                <li
                  key={item.id}
                  className={`flex items-center gap-3 px-4 py-2.5 cursor-pointer ${
                    index === selectedIndex ? "bg-slate-50" : ""
                  } hover:bg-slate-50`}
                  onClick={() => {
                    item.action();
                    setOpen(false);
                  }}
                >
                  <span
                    className={`px-1.5 py-0.5 text-[9px] font-semibold uppercase tracking-[0.1em] rounded ${
                      item.category === "orders"
                        ? "bg-amber-100 text-amber-800"
                        : item.category === "buyers"
                        ? "bg-emerald-100 text-emerald-800"
                        : item.category === "pages"
                        ? "bg-sea-100 text-sea-800"
                        : "bg-rose-100 text-rose-800"
                    }`}
                  >
                    {item.category}
                  </span>
                  <div className="flex-1 min-w-0">
                    <p className="font-medium text-slate-900 truncate">{item.label}</p>
                    {item.description && (
                      <p className="text-[11px] text-slate-500 truncate">{item.description}</p>
                    )}
                  </div>
                  {item.shortcut && (
                    <kbd className="font-mono text-[10px] px-1.5 py-0.5 bg-slate-100 border border-line rounded text-slate-500">
                      {item.shortcut}
                    </kbd>
                  )}
                </li>
              ))}
            </ul>
          )}
        </div>

        <div className="border-t border-line px-3 py-2 text-[11px] text-slate-400">
          ⌘K to close · ↑↓ to navigate · Enter to open
        </div>
      </div>
    </div>
  );
}
