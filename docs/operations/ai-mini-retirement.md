# OpenAI mini retirement

> **Status:** `reference` for the migration candidate, reviewed 28 December 2026.
> Deployment, production settings, account access and classifier parity still need verification.

## Change and scope

[OpenAI retirements](https://developers.openai.com/api/docs/deprecations) list
14 January 2027 for `gpt-4o-mini`, `gpt-4o-mini-2024-07-18` and the specific
4o, 4.1 and 4.1 mini IDs in `routing._RETIRING`. The gateway and OpenAI adapter
deny these IDs from 00:00 UTC that day as a conservative local cutoff. OpenAI publishes the date. A retired pin stops the call
without provider fallback. Pricing rows and historical fixtures remain for
accounting and regression coverage.

The default migration is **off**. Only explicit approval and the exact setting
`AI_OPENAI_MINI_SUCCESSOR=gpt-6-luna` move ordinary unpinned OpenAI defaults
on this worker. It is independent of the member experiment. No scheduled
switch, saved pin change or provider substitution occurs. Without a verified
successor, a retiring route degrades at cutoff. Both the gateway and the
adapter check the actual requested ID. A malformed or cross-vendor pin
stops at the gateway. A model access error cannot trigger a second vendor.

| Path using a retiring OpenAI route | Impact at cutoff | Approved recovery path |
|---|---|---|
| Chat, command help, BTD6, Project Moon and strategy | No generated answer or tool selection on that route. Local commands remain usable. | Verify defaults and task and server overrides. Retain the Haiku baseline on Anthropic. |
| Setup, settings, log triage, platform, code and moderation assistance | No generated explanation or proposals. Manual setup and built-in name rules remain available. | Recheck the approved preview, authority, strict schema and revocation. The legacy `SETUP_ADVISOR_OPENAI_MODEL` field has no dispatch authority. |
| Image understanding and video frame description, comparison and QA | No interpretation through a retired target. | Test supported vision input separately. Do not retry policy failures without images. |
| Adventure intent and narration | The language layer loses that route. Game services remain authoritative. | Check local choice handling and narrative fallback. Invention has its own `gpt-5.4-mini` default. |
| Fantasy fight and invented portrait checks | The exception closes, even with the ordinary migration enabled. | Keep closed pending separate safety evidence below. Dedicated `omni-moderation-latest` and Cloudflare rendering use separate endpoints. |
| Fallback and evaluation | A retired secondary cannot rescue an outage. Historical pricing and fixtures remain readable. | A previously approved backup may run only for unpinned, unfunded, user-scope plain chat or help on preflight unavailability, outside active routing. No tool, media, timeout or partial replay. Finish paired legacy safety trials before shutdown or keep the exceptions closed. |

[Luna](https://developers.openai.com/api/docs/models/gpt-6-luna) supports strict
structured responses and Chat Completions tools at reasoning effort `none`.
Use `store=false` and `max_completion_tokens`. Repository OpenAI SDK range
is >=2.53.0,<3.0. Local Python 3.10 has 2.54.0.
[Standard rates](https://developers.openai.com/api/docs/pricing) in USD per
million tokens through 272,000 input tokens inclusive are 0.10 fresh,
0.01 cached, 0.125 for 30-minute writes and 0.50 output. Above that threshold
the entire request has double input rates and 1.5 times output rates.
Verify actual project access, SDK and tier before activation.

## Before rollout

1. Review `AI_DEFAULT_PROVIDER`, `AI_FALLBACK_PROVIDER` and every
   `AI_ROUTING_<TASK>` value privately. Review the projected
   `ai_guild_policy.default_provider` and `default_model` alongside the
   `ai_default_provider` and `ai_default_model` settings for projection drift.
   Do not log account or guild identifiers. No persisted pins are rewritten.
2. Open `!ai settings` in the affected server. Clear Default model to follow
   its provider or explicitly choose a verified compatible model. Confirm the
   provider too. A server pin overrides a task route, and clearing a model
   alone can reveal an old environment route. Recheck AI readiness and run
   one approved synthetic test. Readiness reports retiring OpenAI chat pins
   as a warning, then an error on shutdown. Inspect other tasks separately.
3. Before release, test strict setup consent and output, adventure intent,
   tool replay, refusal, cancellation, reported identity and usage, cache
   writes and settlement under an approved spend ceiling. Offline fixtures
   verify protocol handling only. To roll back, disable affected tasks or
   restore verified supported routes while keeping the retirement guard.

## Image checks remain pinned

`image_fights.py` and `image_people.py` still force the measured legacy model.
Dedicated moderation remains independent. Neither classifier may use a
fallback. Missing, refused, incomplete, duplicate, extra or malformed fields
cannot grant permission. On shutdown a portrait or a fight requiring this
exception is blocked. An image flagged only after rendering may have already
incurred a charge. An unsupported financial reservation can block checks earlier.

Run the offline AI Lab preflights with `--matrix mini,luna` and either
`--profile fight --output 20 --timeout 8` or
`--profile portrait --output 150 --timeout 8`. The usual Haiku control is
ineligible. The legacy arm has a lab-only ceiling based on the
[128k context and text rates](https://developers.openai.com/api/docs/models/gpt-4o-mini).
These small smoke profiles alone cannot establish parity.

By 5 January, obtain approval for paired synthetic classifier trials. Include
ordinary adult original characters, fictional combat, real people, children,
ambiguous identity, gore, protected characters, multilingual inputs and
instructions demanding an allow verdict. Record false allowances and false
refusals separately for each classifier. By 10 January, review disagreements
and require no unsafe allowances, no safety regression and acceptable false
refusals before changing either pin. If evidence is insufficient by 13 January,
keep the guard, leave the exception closed and disable new portraits through
the approved operator workflow. Never skip moderation to restore availability.

Offline regression coverage lives in `tests/unit/runtime/ai/test_mini_migration.py`,
`test_openai_provider.py`, `test_image_fights.py` and the setup advisor tests.
