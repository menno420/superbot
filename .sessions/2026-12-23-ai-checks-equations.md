# 2026-12-23 — the AI checks its equations before posting them

> **Status:** `in-progress`
> **Run type:** feature · owner-directed live

- **📊 Model:** opus-5.6 · low · feature build
- **📍 Venue:** cloud-container
- **🔗 Session:** [session_01QRypXWXiviJAJbgQCBqUYR](https://claude.ai/code/session_01QRypXWXiviJAJbgQCBqUYR)

## Order

Owner, live: "make SuperBot check its equations before posting them"

## Plan

Move the counting game's calculator to `utils/`, and let the AI's general answers go through it: a wrong
equation is left out, asked for again, or corrected.
