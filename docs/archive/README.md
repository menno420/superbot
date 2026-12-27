# docs/archive — retired content (do not act on it)

> **Status:** `archive` — retired docs kept only for history. **Do not implement against
> these.** Start at `docs/current-state.md` for what is true now, and the subsystem folios
> for area state.

**Belongs here:** a page whose moment has passed, kept because other pages cite it. **Not here:** anything
a session still acts on.

This folder holds superseded docs moved out of the live tree so the top level and
`docs/planning/` stay navigable. Everything here is a dated snapshot whose conclusions
were either shipped, replaced, or rolled into the living docs.

## Retired 2026-06 planning / audit burst

- `repo-cartography-2026-06-04.md` — early whole-repo cartography; superseded by the
  subsystem folios + `docs/repo-navigation-map.md`.
- `superbot-source-of-truth-index-2026-06-05.md` — an index router from the 2026-06-05
  burst; superseded by `docs/AGENT_ORIENTATION.md`.
- `superbot-next-session-roadmap-2026-06-05.md` — a point-in-time next-session roadmap.
- `superbot-architecture-priority-map-2026-06-05.md` — a point-in-time priority map.
- `stability-preimplementation-plan-2026-06-05.md` /
  `stability-implementation-plan-refined-2026-06-05.md` — stability plans; the stability
  work is the accepted `#535` baseline (`docs/current-state.md`).
- `cog-functionality-audit-2026-06-05.md` — a dated cog audit snapshot.

> Anything genuinely current was routed to `docs/current-state.md`, the folios, or the
> active trackers before these were archived. If you need a fact from here, verify it
> against source first.

## Finished plans

[`planning/`](planning/README.md) holds the plans that were carried out or replaced. Until 2026-12-22 they
stayed in `docs/planning/`, marked `historical`, so that links to them kept working. They now move here
when they are finished: fleet-manager's `tools/archive_move.py` rewrites the links first (owner,
2026-12-22: files may move to a more logical place).

Finished **audits** still stay in [`docs/audits/`](../audits/README.md), marked `historical`.

## Fleet handoffs

The July transfers explain where the records went. None authorizes a session,
a rebuild or a scheduled run today. For current work follow the
[Fleet Manager route](https://github.com/menno420/fleet-manager/blob/main/README.md).
The local checker resolves Markdown files inside SuperBot. This table records
the external destinations verified on Fleet Manager main on 28 December 2026.

| Original | External record | How to read it |
|---|---|---|
| [builder](planning/round3-founding-package-builder-2026-07-10.md) | [registry metadata](https://github.com/menno420/fleet-manager/blob/main/projects/superbot-next/meta.md) | Merged into SuperBot 2.0 |
| [idea](planning/round3-founding-package-idea-engine-2026-07-10.md) | [registry metadata](https://github.com/menno420/fleet-manager/blob/main/projects/idea-engine/meta.md) | Merged into Ideas Lab |
| [product](planning/round3-founding-package-product-forge-2026-07-10.md) | [registry metadata](https://github.com/menno420/fleet-manager/blob/main/projects/product-forge/meta.md) | July package metadata only |
| [simulator](planning/round3-founding-package-simulator-2026-07-10.md) | [registry metadata](https://github.com/menno420/fleet-manager/blob/main/projects/sim-lab/meta.md) | Merged into Ideas Lab |
| [substrate](planning/round3-founding-package-substrate-kit-2026-07-10.md) | [registry metadata](https://github.com/menno420/fleet-manager/blob/main/projects/substrate-kit/meta.md) | Merged into Self Improvement |
| [fleet-centralization-plan-2026-07-11](planning/fleet-centralization-plan-2026-07-11.md) | [`docs/planning/2026-07-14-central-docs-plan.md`](https://github.com/menno420/fleet-manager/blob/main/docs/planning/2026-07-14-central-docs-plan.md) | Mixed-era plan |
| [fleet-review-2026-07-11](planning/fleet-review-2026-07-11.md) | [`docs/planning/2026-07-14-central-docs-plan.md`](https://github.com/menno420/fleet-manager/blob/main/docs/planning/2026-07-14-central-docs-plan.md) | Mixed-era plan |
| [fleet-review-2026-07-11](planning/fleet-review-2026-07-11.md) | [`docs/fleet-triage.md`](https://github.com/menno420/fleet-manager/blob/main/docs/fleet-triage.md) | Historical register |
| [trigger-health-order-2026-07-12](../owner/trigger-health-order-2026-07-12.md) | [`docs/trigger-health-spec.md`](https://github.com/menno420/fleet-manager/blob/main/docs/trigger-health-spec.md) | Read the era note first |
