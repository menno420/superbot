# 2026-12-26 — Plan: website, changelog, feature stages and trustworthy AI help

> **Status:** `complete`
> **Run type:** owner-directed

- **📊 Model:** claude · opus-5.6 · low · planning
- **📍 Venue:** owner laptop (Windows), fresh clone. Both websites opened as a visitor. No login, no Discord session, no
  paid call, no setting or server changed.

## ⟲ Previous-session review

The awareness session measured before it advised, and its probes were reusable here. It kept to the bot, so nobody noticed
that the control panel its reader is sent to has no login. Improvement: a plan that names a surface opens that surface
once, live, before it counts on it.

## What was done

- Talked through seven topics with the owner, one at a time; his choices are Q-0286.
- Wrote [the plan](../docs/planning/website-stages-ai-help-plan-2026-12-26.md): 13 steps, a first stage for all 48
  features, one name for the 14 that had several, and where AI may write. It extends the awareness plan.
- Read #2711, #2712 and #2713 and merged none of them.

## Context delta

- **Needed but not pointed to:** the panel's real address. `dashboard/README.md` names one that is gone; step 5 corrects it.
- **Pointed to but didn't need:** the June readiness maps.
- **Discovered by hand:** `/admin` on the live panel says login is not set up, while `/healthz` says ok. The agent had
  first told the owner that the panel covers most daily work; only the demo does.
- **Decisions made alone:** the order of the steps, and the defaults for AI on the website (model, $5 a month, 10
  questions a day, 50 test questions). Marked as defaults in the plan.
- **Weak point:** the stage list rests on earlier reports. Nothing was tested again.

## 💡 Session idea

Let the panel's `/healthz` also say whether login and the link to the bot are set up, as yes or no. The monitor could then
report "demo only" where it now sees a healthy panel.

## 📤 Run report

- **Did:** research, a talk and a plan. No change in `disbot/`, `botsite/` or `dashboard/`.
- **⚑ Self-initiated:** none
- **⚑ Owner decisions needed:** yes or no to building the plan; review of #2711, #2712 and #2713.
- **⚑ Owner manual steps:** none now. Step 5 needs about 15 minutes of him later.
- **↪ Next:** step 1 of the plan, after his yes. #2713 proposes the same work, so claim it first.

## 📊 Telemetry

| Metric | Value |
|---|---|
| New ideas contributed | 1 |
| Ideas groomed | 0 |
