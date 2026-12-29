# 2026-12-29 — Role editor callback safety

> **Status:** `complete`
> **📊 Model:** gpt-6

## Context delta

- **Needed but not pointed to** — the callback task spans the view check and redraw.
- **Pointed to but didn't need** — release controls.
- **Discovered by hand** — two queued picks can see different emoji after message fetch.
- **Decisions made alone** — reject a second click privately while the edit is in progress.
- **Flagged for maintainer** — clicks before Discord dispatch remain unverified.
- **Improvement** — tests pause fetch and edit to force overlap and replay old controls. The single-message check also covers the private recovery helper.

## 📤 Run report

- **Did:** Guard emoji steps and role menu redraws. **Outcome:** submitted for checks.
- **Shipped:** Draft #2847 for coordinated review. No live changes. GitHub connector only, branch discovery limited to returned matches.
- **Run type:** manual
- **⚑ Owner decisions needed:** none
- **⚑ Owner manual steps:** none
- **⚑ Self-initiated:** none
- **↪ Next:** Coordinator reviews CI and retries fast transitions under supervision.

## 📊 Telemetry

| Metric | Value |
|---|---|
| PRs merged this session | 0 |
| CI-red rounds | 2 including draft session gate and the refusal-count invariant |
| Repo-rule trips | 0 |
| New ideas contributed | 0 |
| Ideas groomed | 0 |
