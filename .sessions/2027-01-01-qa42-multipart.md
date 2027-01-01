# 2027-01-01 — Multipart dimension assertion

> **Status:** `complete`
> **📊 Model:** gpt-6

## Context delta

- **Needed but not pointed to:** #2838 QA41 follow-up.
- **Pointed to but didn’t need:** Provider changes.
- **Discovered by hand:** See the reproduction below.
- **Decisions made alone:** Keep unrelated changes separate.
- **Flagged for maintainer:** No deployment or configuration changes.
- **🛠 Friction → guard:** Exercise the failure before checking the fix.

## 📤 Run report

A boundary containing 1024 counted six matches for two correct fields. Decode the MIME parts and compare each field including its value. Offline aiohttp probes passed for both boundaries and rejected a wrong width. No model calls.
