# 2026-12-30 — link-guard

> **Status:** `in-progress`
> **📊 Model:** gpt-6

## Context delta

- **Needed but not pointed to:** #2838 QA34 close.
- **Pointed to but didn’t need:** Live access.
- **Discovered by hand:** Two competing setters could overwrite a newer location or accept a missing row. Freeze the original before send, check it in the write and gate first-send cleanup. Six isolated repost probes failed before and passed after. This cannot prevent duplicate dispatch. Supervised approval required.
- **Decisions made alone:** Synthetic checks only.
- **Flagged for maintainer:** See PR checks and #2838 for acceptance.
- **🛠 Friction → guard:** Exercise failure paths in CI.

## 📤 Run report

Two competing setters could overwrite a newer location or accept a missing row. Freeze the original before send, check it in the write and gate first-send cleanup. Six isolated repost probes failed before and passed after. This cannot prevent duplicate dispatch. Supervised approval required.
