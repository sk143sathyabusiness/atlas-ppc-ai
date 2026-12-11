# Efficiency, productivity & data-grounded assistant — implementation plan (draft)

## Decisions
- First feature set: rule-based answer router + no-AI mode.
- Rule engine answers all 5: overdue orders, ex-factory ≤7d with balance, top buyers by PO qty, weakest stage, open TNA by assignee.
- Saved views: local-only (localStorage + URL params).
- Assistant becomes fully deterministic; OpenRouter fallback removed when no key. No LLM dependency for answers.

## Goal
Reduce AI token spend to zero for common questions, make chat work from loaded data without AI, and improve planner productivity with saved views + keyboard navigation.

## Scope (backend)
- New `backend/src/services/assistant_rules.py`: intent classifier (regex/keyword) + deterministic handlers returning `{answer, bullets[], source_screen}`.
- Refactor `assistant.py:build_context` → keep compact snapshot for fallback? Since fully deterministic, remove OpenRouter path; `stream_reply` calls rule engine; if no match returns "not found + screen".
- Add `/api/assistant/answer` (POST {question}) returning JSON (no streaming) + keep `/api/assistant/status` reporting `mode: "deterministic"`.
- Cache context per question-hash for CACHE_TTL_SECONDS; invalidate on ingest (hook uploads/ingest).

## Scope (frontend)
- `Assistant.tsx`: remove streaming; call new endpoint; render answer + bullets; quick prompts unchanged.
- Saved views: `lib/savedViews.ts` (localStorage), Orders/Stage pages read `?view=` param; "Save view" button.
- Command palette (Ctrl+K) searching orders/buyers/pages (client-side from cached data).

## Validation
- Unit tests for each rule handler with fixture snapshot.
- `npm run build`, backend compileall + app import.
- Manual: ask each quick prompt → correct numbers; no network to OpenRouter.

## Risks
- Rule coverage gaps: add "not found + screen" fallback.
- Cache invalidation on ingest must be wired.

## Open
- None blocking. Ready to implement.