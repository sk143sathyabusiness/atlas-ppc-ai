import { useEffect, useRef, useState } from "react";

import { api, ApiError } from "../api/client";
import { useAssistantStatus } from "../api/hooks";
import type { ChatTurn, AssistantAnswer } from "../lib/types";

const QUICK_PROMPTS = [
  "What should I chase today?",
  "Which orders are overdue, and by how much?",
  "Summarise open TNA by assignee.",
  "Where is stage progress weakest?",
];

export default function Assistant() {
  const status = useAssistantStatus();
  const [open, setOpen] = useState(false);
  const [turns, setTurns] = useState<ChatTurn[]>([]);
  const [draft, setDraft] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const abort = useRef<AbortController | null>(null);
  const scroller = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    const node = scroller.current;
    if (node) node.scrollTop = node.scrollHeight;
  }, [turns, open]);

  if (!status.data?.enabled) return null;

  async function send(question: string) {
    const text = question.trim();
    if (!text || busy) return;
    const history: ChatTurn[] = [...turns, { role: "user" as const, content: text }].slice(-8);
    setTurns([...history, { role: "assistant", content: "…" }]);
    setDraft("");
    setError(null);
    setBusy(true);
    const controller = new AbortController();
    abort.current = controller;
    try {
      const result: AssistantAnswer = await api.assistantAnswer(text, controller.signal);
      setTurns((current) => {
        const next = [...current];
        const last = next.length - 1;
        if (last >= 0 && next[last].role === "assistant") {
          let content = result.answer;
          if (result.bullets.length > 0) {
            content += "\n\n" + result.bullets.map((b) => `• ${b}`).join("\n");
          }
          content += `\n\n— Source: ${result.source_screen}`;
          next[last] = { ...next[last], content };
        }
        return next;
      });
    } catch (caught) {
      if ((caught as Error).name !== "AbortError") {
        setError(
          caught instanceof ApiError ? caught.message : "The assistant could not answer."
        );
        setTurns((current) => current.slice(0, -1));
      }
    } finally {
      abort.current = null;
      setBusy(false);
    }
  }

  return (
    <>
      {!open ? (
        <button
          type="button"
          className="btn-signal fixed bottom-4 right-4 z-30 shadow-card"
          onClick={() => setOpen(true)}
        >
          Ask ATLAS
        </button>
      ) : null}

      {open ? (
        <aside className="fixed inset-y-0 right-0 z-40 flex w-full max-w-md flex-col border-l border-line bg-white shadow-xl">
          <header className="flex items-center justify-between border-b border-line bg-brand px-3 py-2.5">
            <div>
              <p className="text-[13px] font-semibold text-white">Ask ATLAS</p>
              <p className="truncate font-mono text-[10px] text-slate-400">
                {status.data?.mode ?? "deterministic"} · read-only over current data
              </p>
            </div>
            <button
              type="button"
              className="px-2 py-1 text-[11px] font-semibold text-slate-300 hover:text-white"
              onClick={() => {
                abort.current?.abort();
                setOpen(false);
              }}
            >
              Close
            </button>
          </header>

          <div ref={scroller} className="flex-1 overflow-y-auto px-3 py-3">
            {turns.length === 0 ? (
              <div>
                <p className="text-xs leading-relaxed text-slate-500">
                  Answers come only from the loaded production data: PO coverage,
                  stage progress, buyers, urgent ex-factory dates and open TNA.
                </p>
                <div className="mt-3 grid gap-1.5">
                  {QUICK_PROMPTS.map((prompt) => (
                    <button
                      key={prompt}
                      type="button"
                      className="border border-line px-2.5 py-1.5 text-left text-xs text-slate-700 hover:bg-slate-50"
                      onClick={() => void send(prompt)}
                    >
                      {prompt}
                    </button>
                  ))}
                </div>
              </div>
            ) : (
              <ul className="space-y-2">
                {turns.map((turn, index) => (
                  <li
                    key={`${turn.role}-${index}`}
                    className={
                      turn.role === "user"
                        ? "border border-amber-200 bg-amber-50 px-2.5 py-1.5"
                        : "border border-line bg-shell px-2.5 py-1.5"
                    }
                  >
                    <p className="mb-0.5 text-[9px] font-semibold uppercase tracking-[0.1em] text-slate-500">
                      {turn.role === "user" ? "You" : "ATLAS"}
                    </p>
                    <p className="whitespace-pre-wrap text-[12.5px] leading-relaxed text-slate-700">
                      {turn.content}
                    </p>
                  </li>
                ))}
              </ul>
            )}
            {error ? (
              <p className="mt-2 border border-rose-200 bg-rose-50 px-2 py-1.5 text-[11px] text-rose-700">
                {error}
              </p>
            ) : null}
          </div>

          <form
            className="border-t border-line px-3 py-2.5"
            onSubmit={(event) => {
              event.preventDefault();
              void send(draft);
            }}
          >
            <textarea
              className="field h-16 resize-none"
              value={draft}
              placeholder="Ask about an order, buyer, stage or TNA due date"
              onChange={(event) => setDraft(event.target.value)}
              onKeyDown={(event) => {
                if (event.key === "Enter" && !event.shiftKey) {
                  event.preventDefault();
                  void send(draft);
                }
              }}
            />
            <div className="mt-1.5 flex items-center justify-between">
              <p className="text-[10px] text-slate-400">Enter sends · Shift+Enter newline</p>
              <div className="flex gap-1.5">
                {busy ? (
                  <button
                    type="button"
                    className="btn-ghost px-2 py-1 text-[11px]"
                    onClick={() => abort.current?.abort()}
                  >
                    Stop
                  </button>
                ) : null}
                <button
                  type="submit"
                  className="btn-primary px-2.5 py-1 text-[11px]"
                  disabled={busy || !draft.trim()}
                >
                  Ask
                </button>
              </div>
            </div>
          </form>
        </aside>
      ) : null}
    </>
  );
}
