# 2026-12-26 — Role access and restricted Help retest

> **Status:** final
> **Run type:** owner-directed

- **📊 Model:** GPT-6 · Codex
- **📍 Venue:** Windows, Discord Desktop and Chrome

[Live observations and limitations](../docs/audits/discovery-2026-12-26.md#role-cleanup-delegation-and-recovery--26-december)

## ⟲ Previous-session review

Merged #2668 after checks passed. Finished both outstanding deletions and the new isolated delegation batch. All grants were removed. Both catches are intact. #2644 was separate and untouched.

## Context delta

- **Needed but not pointed to:** discord.py command lookup can accept only the first word. Exercise the real Bot resolver and slash entry, not only finder fixtures.
- **Pointed to but didn't need:** active server changes and provider setup.
- **Prevention:** Include navigation tests with restricted Help, simulate an interaction denial when the cache disagrees and compare delegated visibility with direct commands.

## 📤 Run report

- **Did:** tested three access levels, canceled and revoked before deletion, checked Help under a bot-only denial and verified private inventory, balance and catches · **Outcome:** partial
- **Shipped:** #2669 role controls, #2670 task phrases, #2671 restricted Help, #2672 AI guidance, #2673 management revocation guard
- **Run type:** manual
- **⚑ Owner decisions needed:** none for the shipped fixes
- **⚑ Owner manual steps:** confirmed irreversible role cleanup, confirmed Chrome readiness and authorized the isolated delegation batch
- **↪ Next:** resolve the administrator visibility and delegated role mismatch without exposing other admin features. Repeat stale Edit on the next approved delegation fixture.

## 📊 Telemetry

| Metric | Value |
|---|---|
| PRs merged before this record including #2668 | 6 |
| Runtime PRs with a failed implementation CI run | 1 |
| New ideas contributed | 0 |
| Ideas groomed | 0 |
