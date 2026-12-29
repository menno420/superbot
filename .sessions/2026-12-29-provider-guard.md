# 2026-12-29 — Session 05 OpenAI retirement guard

> **Status:** `complete`
> **Run type:** manual
> **📊 Model:** gpt-6

## 📤 Run report

- **Did** — Prepared [#2812](https://github.com/menno420/superbot/pull/2812) from main 1057a8a51. Held for coordinated review. No production changes.
- **Outcome** — 134 focused offline passes, strict architecture zero errors, 35 tracked warnings. No account or live API checks.
- **Owner decisions needed** — Approve a successor and safety parity separately or accept restricted availability. Keep funding variables absent.
- **Owner manual steps** — Verify effective pins and a worker window with the release controller.
- **Self-initiated** — none.
- **Next** — Confirm final CI. Carry the per-hop check forward when integrating #2770. Never roll back past cutoff to unguarded dispatch.

## Release review

On main the provider default without configuration is deterministic. Anthropic general,
BTD6, Project Moon and Help use Haiku 5.5 unless overridden. Check guild provider
and model, task routing, default provider, fallback and any in-process overrides.
No effective production pins were read. Every OpenAI task default except Adventure
invention (5.4 mini) resolves to 4o mini, including tasks missing from the table.
Check setup, settings, explanations, moderation assistance, video and Adventure separately.
The setup model field is stored but the gateway decides. Image moderation is separate.

The guard denies 4o, 4o mini, 4.1 and 4.1 mini and the five listed snapshots.
No rollover to Luna. Operator action requires a verified route, price, privacy
approval, safety parity where relevant and a coordinated worker release. After
cutoff, leave affected paths disabled or degraded until then. Known portrait
unavailability stops before image reservation. A fight flag may arrive after
rendering and reserved units still count. Usage Meter retains historical estimates.
No new charge or funding authority. Denied hops never enter provider observation.

Simulating 15 January 2027 exposed test routes that could no longer reach
scripted providers. After repair 1,354 tests passed across runtime AI, offline
evals, setup services and Usage Meter. Reconcile with #2770 by keeping its
routing, stricter transport and consent gates, the funding follow-up check
and the portrait preflight. Regenerate conflicting web exports on the final base.

## Context delta

- **Needed but not pointed to** — [provider schedule](https://developers.openai.com/api/docs/deprecations) for the full list and snapshots.
- **Pointed to but didn't need** — paid evaluations.
- **Discovered by hand** — setup stores a legacy model string but sends through gateway routing. SDK retries could hide attempts.
- **Decisions made alone** — stop at midnight UTC on the published date. Keep the existing provider and price records.
- **Flagged for maintainer** — explicit OpenAI and default mini routes degrade. Both optional image exceptions close.
- **🛠 Friction → guard** — simulated shutdown broke fixture dispatch. Use synthetic models and exercise the real boundary across a tool hop.

## 📊 Telemetry

| Metric | Value |
|---|---|
| PRs merged this session | 0 |
| CI-red rounds | 1 (generated source line references) |
| Repo-rule trips | 0 |
| New ideas contributed | 0 |
| Ideas groomed | 0 |
