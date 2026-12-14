# Plan: animated overview visual driven by score/task analysis + alerts

Target: `.kilo/plans/1797053589083-overview-alert-animation-plan.md`

## Goal
Add an animated visual to the Overview page that reflects the "score task / analysis / alert" state the Overview already computes (rule-based predictions, alert banners, overdue task counts), rendered in a "picture"-like visual (static SVG/CSS frame + motion), without new dependencies.

## Known context (from .ai memory, verified against repo knowledge)
- Overview already shows: KPI cards, mail banner (when `smtp_configured=false`), alert banners ("Tna most-overdue", "QueryDesk likely-missed SLA", "portal open-query cap" warnings), rule helpers in `frontend/src/lib/insights.ts` (`ticketPrediction`, `queryPrediction`, `taskPrediction`, `PORTAL_OPEN_QUERY_CAP=20`), recharts lazy chart chunks.
- Project rules (HANDOVER): no animation library; motion is CSS-only; animate only `transform`/`opacity`; one-shot animations; respect `prefers-reduced-motion`; every empty state carries one action; tables use `table-base`.

## Proposed design
1. New lazy or eager small component, e.g. `frontend/src/components/OverviewAlertAnimation.tsx`, rendered on the Overview hero/summary strip.
2. Input: one aggregate derived from existing hooks/data already on the Overview (no new API calls): worst signal = `taskPrediction`/`ticketPrediction` overdue/at-risk count, `queryPrediction` likely-missed count, portal open-query count vs cap, mail config state.
3. Visual: an inline SVG "score dial"/"alert ticker" in a fixed aspect ratio ("picture" frame) with three rings/lanes (task score, query score, alert count) and a single CSS keyframe that draws/fills once (stroke-dashoffset transition) — no infinite loops.
4. Motion: CSS-only keyframes in `frontend/src/index.css` (`@keyframes`), gated by `@media (prefers-reduced-motion: reduce)` (animation: none). Only transform/opacity where applicable; use SVG geometry transitions for the dial so no transform-only hacks are needed.
5. Data flow: Overview already has the data via its queries; the component receives computed booleans/numbers via props (no new fetch).

## Decisions / open questions (need user input if blocking)
- Q1: should the animation replace, or accompany, the existing alert banners on Overview? (Recommend: accompany, banner stays, animation is a summary visual near the KPIs.)
- Q2: "picture format" - inline SVG data-visual (recommended) vs an exported .png/.gif asset. Recommend inline SVG (repo convention: no binary assets committed except published build outputs).
- Q3: which signals drive the dial? Recommended: worst of (a) tasks predicted overdue/at-risk, (b) queries likely missed SLA / portal-cap warning, (c) mail unconfigured alert.

## Files to touch
- `frontend/src/pages/Overview.tsx` (render the new visual in the hero/summary strip)
- new `frontend/src/components/OverviewAlertAnimation.tsx` (SVG frame + CSS classes)
- `frontend/src/index.css` (keyframes, reduced-motion guard)
- rebuilt tracked root assets via `cd frontend && npm run build`

## Validation
- `cd frontend && npm run build` (tsc -b + vite + publish) must pass; grep built entry for the new chunk/classes; no vendor-* preload changes.
- No browser check available in this environment.

## Rollout
- Push; Git-connected Cloudflare deploy republishes root assets. Owed: live visual check.
