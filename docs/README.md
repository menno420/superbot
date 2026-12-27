# docs — how the bot and its documentation are arranged

> **Status:** `reference` — the folder's front page. It points; the pages it names decide.

**Belongs here, at the top level:** a rule or a map that holds for the whole bot.
**Not here:** anything about one area, one plan or one moment. Those have a folder below.

For current priorities open [NEXT-TASKS](NEXT-TASKS.md). For dependencies see the [roadmap](roadmap.md).

New here? [`AGENT_ORIENTATION.md`](AGENT_ORIENTATION.md) says what to read for which task.

## The folders

| Folder | What belongs there |
|---|---|
| [`subsystems/`](subsystems/README.md) | One page per area of the bot: how it works, its state, its plans. **Start here for a feature.** |
| [`planning/`](planning/README.md) | Plans that can still be built. |
| [`ideas/`](ideas/README.md) | Captures, promotion decisions and links to work already built. |
| [`decisions/`](decisions/README.md) | Architecture decisions, and why. |
| [`health/`](health/README.md) | The bug book and the health and diagnostics pages. |
| [`operations/`](operations/README.md) | Running things: deploys, CI, environment variables, hooks. |
| [`owner/`](owner/README.md) | Questions to the owner and the owner's answers. |
| [`current-state/`](current-state/README.md) | Historical snapshots of the five sectors. Use [current state](current-state.md) today. |
| [`audits/`](audits/README.md) | Dated checks of the bot or the docs. |
| [`analysis/`](analysis/README.md) | Long studies: the July 2026 rebuild research. |
| [`architecture/`](architecture/README.md) | Overviews of how the code hangs together, some of them generated. |
| [`ai/`](ai/README.md) · [`btd6/`](btd6/README.md) · [`setup-platform/`](setup-platform/README.md) · [`building-roadmap/`](building-roadmap/README.md) · [`ux/`](ux/README.md) | Reference material for one area. Read its page in `subsystems/` first. |
| [`agent/`](agent/README.md) · [`ultracode/`](ultracode/README.md) · [`research/`](research/README.md) | How agents work on this repository. |
| [`eap/`](eap/README.md) · [`retro/`](retro/README.md) | Closed records of July 2026. |
| [`archive/`](archive/README.md) | Finished plans and pages. Nothing in it is a task. |

## The pages beside this one

- **What is true and what is next:** [`current-state.md`](current-state.md) ·
  [`NEXT-TASKS.md`](NEXT-TASKS.md) · [`roadmap.md`](roadmap.md) · [`bot-changelog.md`](bot-changelog.md)
- **Rules that bind every change:** [`collaboration-model.md`](collaboration-model.md) ·
  [`architecture.md`](architecture.md) · [`ownership.md`](ownership.md) ·
  [`runtime_contracts.md`](runtime_contracts.md) · [`helper-policy.md`](helper-policy.md) ·
  [`capability-authority.md`](capability-authority.md) ·
  [`ai-config-ownership.md`](ai-config-ownership.md)
- **Maps:** [which folder a piece of code belongs in](repo-navigation-map.md) ·
  [every command](help-command-surface-map.md) · [the five planning sectors](repo-sector-map.md) ·
  [what can be reviewed separately](repo-review-map.md)
