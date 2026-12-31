# 2026-12-31 — runtime names

> **Status:** `complete`
> **📊 Model:** gpt-6

## Context delta

- **Needed but not pointed to:** #2838 provider comparison.
- **Pointed to but didn’t need:** Configuration changes.
- **Discovered by hand:** Runtime drops names beyond 24 and suggests an unsupported filter.
- **Decisions made alone:** Reserve space for a bounded list in the same private embed.
- **Flagged for maintainer:** Runtime counts the log provider and hides its payload. Compare the same view before and after Help.
- **🛠 Friction → guard:** Exercise large snapshots and log exclusion. Cover a failed log provider in both the detail and overflow sections.

## 📤 Run report

Review found that replacing the log snapshot before checking for errors hid provider failure. Check status first and keep raw logs out of the report. See #2955 for tests and exact Actions results. Preserve server admin refusal. No deployment or rollout from this branch.
