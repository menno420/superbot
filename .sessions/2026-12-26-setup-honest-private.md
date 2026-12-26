# 2026-12-26 — Setup that is honest and private

> **Status:** `complete`
> **Run type:** owner-directed

- **📊 Model:** claude · opus-5.6 · low · feature build
- **📍 Venue:** owner laptop (Windows), fresh clone. No paid call, no setting or server changed by hand.

## ⟲ Previous-session review

The plan session named the gap in one line ("the prompt for outside AI is not filtered"), and reading the code showed more:
topics, roles, ids and the server's name went along as well. Improvement: when a plan names a leak, list the fields that
leave, so the step can be measured against that list.

## What was done

Step 1 of [the plan](../docs/planning/website-stages-ai-help-plan-2026-12-26.md), the same work as rank 1 and part of
rank 3 in #2713.

- **Private.** `services/setup_advisor_payload.py` is the only way out: public channels the person picked, a count of the
  others, SuperBot's own slots, and the description without links, ids and names of hidden places. The person sees that
  text and sends it; the server is read again first, and a difference shows the new version. `OpenAISetupAdvisor.ask`
  takes nothing else. Smart Suggestions and the review no longer reach an AI at all.
- **Checked answers.** The AI gets labels instead of ids. An unknown label or slot, a channel the bot can't use, or a
  staff log everybody can read is dropped.
- **Honest.** The review looks at the prepared changes themselves: works, fails with a reason, or not checked. An empty
  draft and an unchecked change are never called fine.
- **Name rules.** Ten became four, tested against the registered features. The welcome channel is a setting and now works.
  Six had no slot at all (rules, main, bot, counting, shop, staff category).

## Context delta

- **Needed but not pointed to:** `channel_slots.SLOTS`, the list of channels an owner may choose.
- **Discovered by hand:** the review printed `rationale` and `notes`, which no recommendation has; its test used a fake
  that did. The old rule tests used a schema made up to fit the rules.
- **Decisions made alone:** no channel is picked beforehand; a channel in a hidden category or with an age limit counts as
  hidden; role settings are "exists, not checked further".
- **Not covered:** nothing was pressed in Discord, and no real AI answered. Whether production uses an outside AI for setup
  (`SETUP_ADVISOR_PROVIDER`) was not looked up.

## 🛠 Friction → guard

Tests that pass on made-up schemas hid seven dead rules. `test_setup_name_rules.py` registers every real `schemas.py` and
fails when a rule points at nothing. Two more tests fail when other code makes an approved payload or calls the setup task.

## 💡 Session idea

Use the same "this is what the AI gets to see" screen as one shared part for every place where a person hands server data
to an AI: later the panel (step 11) and drafts (step 13).

## 📤 Run report

- **Did:** the code above, a news entry for staff, 38 new tests.
- **⚑ Self-initiated:** none
- **⚑ Owner decisions needed:** none for this step.
- **↪ Next:** step 2, the review of #2711 and #2712, or step 3, the feature cards.

## 📊 Telemetry

| Metric | Value |
|---|---|
| New ideas contributed | 1 |
| Ideas groomed | 0 |
