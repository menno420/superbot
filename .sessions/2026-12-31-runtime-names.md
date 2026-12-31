# 2026-12-31 — runtime names

> **Status:** `complete`
> **📊 Model:** gpt-6

## Context delta

- **Needed but not pointed to:** #2838 provider comparison.
- **Pointed to but didn’t need:** Configuration changes.
- **Discovered by hand:** Runtime drops names beyond 24 and suggests an unsupported filter.
- **Decisions made alone:** Reserve space for a bounded list in the same private embed.
- **Flagged for maintainer:** Runtime excludes the log reader. Compare the same view before and after Help.
- **🛠 Friction → guard:** Exercise large snapshots and log exclusion.

## 📤 Run report

Private owner view checked before release. See #2955 for tests and exact Actions results. Preserve server admin refusal. No deployment or rollout from this branch.
