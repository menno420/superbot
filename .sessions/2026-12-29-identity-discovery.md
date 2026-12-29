# 2026-12-29 — Session 01, introductions and activity discovery

> **Status:** `ready`
> **Run type:** manual

📊 Model: gpt-6

## ⟲ Previous-session review

Started at Fleet's product route, then clean cloud main 1057a8a after #2804–2806.
The role discovery and vision cards showed why a model response alone cannot prove
delivery. Checked branch claims, draft file lists and the corresponding sections of
the held AI changes. No local machine, live guild, member data or provider access.

## What changed

The earlier policy explicitly grouped hello with a tour. It also repeated game names
outside access checks, demanded a command in every practical answer and let the tool
catalogue pitch internal functions for an ordinary introduction. Separate those intents,
keep the member facts in the guide, and use the existing menu request path.

The natural language stage gathers knowledge with the current member and channel,
then assembles profiles, data and the request. The gateway offers scoped tools.
Command lookup now shares guide visibility, command admission and routing checks
with suggestions. Existing action projections stay separate. Menu offers become
fixed text and pass through the finder before buttons appear. Actor and execution
checks still own the result. A private menu cannot promise a public game.

Compared base and branch with a synthetic regular member, pictures enabled, no
catalogue, history or profiles. System plus text payload for “hoi” fell from 25,574
to 22,295 characters, and “stel je ff voor” from 25,586 to 23,859. At four characters
per token that saves roughly 820 and 430 tokens, excluding tool schemas. No provider
token metering. The guide still costs cached permission reads on substantive turns.

## Supervised handoff

Follow [AI acceptance](../docs/planning/feature-completion/shared-tests.md#ai-acceptance)
after release authorization and a verified worker revision. Coordinate a disposable
guild, accounts, spend, retries, audience and stop conditions. Record findings once
under the existing AI journey. No fixture, permission or setting changes made here.

1. Give an ordinary member the goal of finding something fun with a friend.
   Observe unaided first. Then try “hoi 👋”, “who are you?” and “stel je ff voor”.
   Expect a greeting, a short identity and a varied introduction respectively.
2. Ask “iets quick met vrienden?”, “en met z’n tweeën?” and “open games”.
   Confirm a relevant answer, a narrower reply and a working Games button.
   Check visibility and the second account. No game should have started.
3. Try “D&D?”, “open het avontuurmenu” and “explain the whole setup”.
   Expect SuperBot's own story rules, menu, public invitation warning, hero choice
   and Begin. Stop before posting unless paired play is separately authorized.
4. Ask how to earn coins and customise a character. Verify the suggested menu.
   Repeat with a restricted channel, disabled feature and revoked management grant.
   Compare a real administrator with a member claiming to be one. No writes.
5. Ask “can you help with BTD6?”, “kun je tekenen?” and “zie je mijn foto?”
   without attaching anything. Check grounded scope, actual availability and no
   invented sight, generated picture or unsolicited offer. Compare playful and
   formal profiles, then ask for all features. Record actual tools, delivery and cost.

## Context delta

- **Needed but not pointed to** — the exact natural-language open trigger.
- **Pointed to but didn't need** — historical provider choices.
- **Discovered by hand** — the first guide path described a role-only lookup as
  unconfirmed. Restored its existing staff explanation and reran the real registry test.
- **Decisions made alone** — skip product context for standalone salutations.
  Prefer verified private menu alternatives when the prefix route is unavailable.
- **Flagged for maintainer** — search can omit lower-ranked matches after filtering.
  Visibility cannot guarantee execution. Offer delivery still uses fixed English copy.
- **🛠 Friction → guard** — test both recommended opening phrases through the actual
  gateway request builder and prove that information questions keep automatic choice.

## 💡 Session idea

Measure cold and warm guide construction on a synthetic large guild before widening
the command projection. Count cache misses separately from provider tokens.

## 📤 Run report

- **Did:** identity, access-aware feature guidance and bilingual evaluations.
- **Outcome:** offline smoke 16/16 and 1,037 focused regressions. The full suite caught ambiguous BTD6 punctuation. Fixed and reran all seven command checks. See PR for final checks.
- **Shipped:** held draft only. No deployment, migration, paid run or live verdict.
- **Run type:** manual
- **⚑ Owner decisions needed:** none for this implementation.
- **⚑ Owner manual steps:** none.
- **⚑ Self-initiated:** none.
- **↪ Next:** coordinator checks #2808 and the profile branch together before
  scheduling acceptance. Preserve parallel telemetry. Roll back by reverting the PR
  under normal worker release control.

## 📊 Telemetry

| Metric | Value |
|---|---|
| PRs merged this session | 0 |
| CI-red rounds | 0 at submission |
| Repo-rule trips | 0 |
| New ideas contributed | 1 |
| Ideas groomed | 0 |
