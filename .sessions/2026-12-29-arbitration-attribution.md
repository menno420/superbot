# 2026-12-29 — Explain configuration warnings with matching keys

> **Status:** `complete`
> **Run type:** supervised integration follow-up
> **📊 Model:** gpt-6

## Context delta

- **Needed but not pointed to** — the embed shows three detail lines.
- **Pointed to but didn't need** — migration and binding repair procedures.
- **Discovered by hand** — a warning can show only optional unset bindings. The provider keeps the latest attribution per key and server, so a counted fallback can also be absent from the sample.
- **Decisions made alone** — filter the existing sample before limiting examples, deduplicate across servers and reserve a line per warning type.
- **Flagged for maintainer** — these are examples across the worker, not a complete list or a diagnosis of a particular server.
- **🛠 Friction → guard** — regression cases cover ordinary unset options ahead of a real fallback, mixed warnings, duplicate keys and absent examples.

## 📤 Run report

- **Did** — changed only the consistency report's explanation. No change to reads, counters, warning thresholds, alerts or the raw diagnostics provider.
- **Outcome** — connector review and synthetic regression cases. Check CI on the integrated revision.
- **Shipped** — draft only. Coordinator owns review and release.
- **⚑ Owner decisions needed** — none.
- **⚑ Owner manual steps** — none.
- **⚑ Self-initiated** — none.
- **↪ Next** — compare the private consistency page with known fallback reads after rollout. Revert this patch to restore the previous explanation.
