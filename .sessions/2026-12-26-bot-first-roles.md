# 2026-12-26 — Bot-first role cleanup and Help

> **Status:** `final`
> **Run type:** owner-directed

- **📊 Model:** GPT-6 · Codex
- **📍 Venue:** Windows, Chrome and Discord Desktop

[Acceptance evidence and remaining live checks](../docs/audits/discovery-2026-12-26.md#bot-first-role-cleanup--26-december)

The record is final for this run. Live verification is partial. Desktop control could not restart because the Windows workspace received incompatible paths. No bot grant was active at the owner’s last check. Both roles still need cleanup.

## ⟲ Previous-session review

The temporary moderator grant had been removed. The empty role remained. Testing cleanup through SuperBot revealed a missing confirmation on the written route and an owner search miss. Keep the two catches and the existing QA boundaries.

## Context delta

- **Needed but not pointed to:** use `!ai readiness` to distinguish a disabled policy from failed AI tool selection.
- **Pointed to but didn't need:** active community setup changes.
- **Prevention:** include picture and compact Help tests with the Help suite. A partial permissions fixture has no send flag.

## 📤 Run report

- **Did:** Compared owner and ordinary member role routes in Acceptance #general · **Outcome:** partial
- **Shipped:** #2665 private confirmation, #2666 bot-first directive, #2667 role discovery and restricted Help
- **Run type:** manual
- **⚑ Owner decisions needed:** none for these releases
- **⚑ Owner manual steps:** owner reordered the helper and confirmed it was unassigned after Windows control disconnected
- **⚑ Self-initiated:** added role hierarchy guidance after testing the actual refusal
- **↪ Next:** resume the private preview, cancellation, exact-ID cleanup and H2 checks from the acceptance record

## 📊 Telemetry

| Metric | Value |
|---|---|
| PRs merged this session before this record | 3 |
| CI-red rounds on runtime PRs | 1 |
| Repo-rule trips | 1 |
| New ideas contributed | 0 |
| Ideas groomed | 0 |
