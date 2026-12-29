# 2026-12-29 — Private role edit receipt

> **Status:** `complete`
> **Run type:** manual

## Arc and checks

The coordinator saw a colour edit succeed in Discord with the private role picker
still active. Main e8f266e6 acknowledged after the write and refreshed only the
shared management list. The private modal now acknowledges before the write,
rechecks current authority and role hierarchy, and replaces the picker only
after success. The private receipt expires after 15 seconds. An unavailable
picker gets a private fallback. Access denial and edit failure keep retry paths.

Connector only. Open roles PRs and branch claims checked, no laptop visibility.
The coordinator owns integration and live acceptance. Check CI for rename,
colour-only, rejected edit, missing receipt, failed acknowledgement and lost
access. In supervised QA, reopen Edit Role and change only a test role colour.
Confirm the private picker closes, the receipt expires and Manage still works.

## Context delta

- **Needed but not pointed to:** modal source message lifetime.
- **Pointed to but didn't need:** no service or database changes.
- **Discovered by hand:** delete confirmation already replaces a private prompt.
- **Decisions made alone:** match the private role receipt lifetime.
- **Flagged for maintainer:** check real Discord modal delivery after rollout.
- **🛠 Friction → guard:** test the private source edit independently of the shared refresh.
- **📊 Model:** gpt-6

## 📤 Run report

- **Did:** repaired stale edit picker · **Outcome:** coordinated candidate
- **Shipped:** draft on `codex/role-edit-receipt-29`
- **Run type:** manual
- **⚑ Owner decisions needed:** none
- **⚑ Owner manual steps:** none
- **⚑ Self-initiated:** none
- **↪ Next:** coordinator checks CI and supervised QA.
