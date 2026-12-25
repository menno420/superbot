# 2026-12-25 — Audit and plan for the owner's wishes

> **Status:** `complete`
> **Run type:** owner-directed

- **📊 Model:** claude · opus-5.6 · low · planning
- **📍 Venue:** Windows laptop

The plan is [`wishes-plan-2026-12-25.md`](../docs/planning/wishes-plan-2026-12-25.md). PR #2648. Documents only.

- Six areas were read for bugs: 72 findings. Other agents tried to disprove each one: 1 was refuted, 1 was fixed by #2647 in the meantime.
  Nobody has pressed them live yet.
- How often servers changed a setting comes from the backup of 2026-12-24 (18 servers), counts only.
- The design of posts on a schedule was attacked by a second agent on a real Postgres: eight serious holes, all taken into the plan.
- Usage, not the number of agents, is the limit on this plan: 15 agents emptied a five-hour block in 25 minutes.

## 💡 Session idea
One checkup of a server that the website, Discord and the AI all read, instead of the four half ones of today. It is part 6 of the plan.

## ⟲ Previous-session review
The commands session (#2647) wrote the owner's rules down in the repo. That made this audit cheap: every agent could be sent to one page.
