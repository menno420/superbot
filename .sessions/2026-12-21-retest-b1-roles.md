# 2026-12-21 — re-test B1: a new server owner can manage roles

> **Status:** `in-progress`
> **Run type:** owner-directed fix (continuation)

- **📊 Model:** opus-5 · high · runtime bugfix
- **📍 Venue:** cloud-container
- **🔗 Session:** [session_01QRypXVZLProfiQaEN9LmEQ](https://claude.ai/code/session_01QRypXVZLProfiQaEN9LmEQ) · "SuperBot Retest 2026-12-21 findings fixes"

## Order

Fix the role findings from ChatGPT's 2026-12-21 re-test ("SuperBot Test 2026-12-21"). Owner:
*"it will be very easy and intuitive to create and manage roles"*.

About to do: exempt the server owner from the actor-hierarchy check (bot hierarchy still
applies), give every blocked-role message a next step, surface self-assign menus and temporary
roles in Role Hub, and fix the diagnostics/expiry/confirmation items.
