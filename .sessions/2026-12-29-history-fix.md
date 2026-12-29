# 2026-12-29 — In-flight chat history and invalidation

> **Status:** complete
> **Run type:** owner-directed integration follow-up
> **📊 Model:** GPT-6

## Context delta

- **Needed but not pointed to** — the interval between a history fetch and reading the clear cutoff.
- **Pointed to but didn't need** — provider and pricing records.
- **Discovered by hand** — #2808 can fetch a message, process its deletion while awaiting the cutoff, then merge the stale text into an empty buffer.
- **Decisions made alone** — discard the affected channel snapshot. Keep live turns and let the next normal read retry. Only outstanding scans hold tokens.
- **Flagged for maintainer** — invalidation depends on observed events. A fresh explicit reply, a request already submitted or a missed event has a separate lifecycle.
- **🛠 Friction → guard** — regression cases drive edit, deletion and bulk deletion during each await, then check isolation and cancellation cleanup.

## 📤 Run report

- **Did** — guarded the Discord history scan and channel buffer on top of #2808 at 043016da.
- **Outcome** — reviewed the interleaving by inspection. Python execution awaits the coordinator's combined CI run. No live claim.
- **Shipped** — draft only. No changes to the original branch, providers, settings or databases.
- **⚑ Owner decisions needed** — none.
- **⚑ Owner manual steps** — none.
- **⚑ Self-initiated** — none.
- **↪ Next** — coordinator reviews and runs tests/evals/test_conversation_continuity.py on the combined head. Verify cancellation and fresh reads with synthetic messages. Revert this follow-up to undo the scan guard.
