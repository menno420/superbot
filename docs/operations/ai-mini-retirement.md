# OpenAI mini retirement

> **Status:** `reference` for the migration candidate, reviewed 27 December 2026.
> Deployment, production settings, account access and classifier parity still need verification.

## Change and scope

[OpenAI retirements](https://developers.openai.com/api/docs/deprecations) list
14 January 2027 for `gpt-4o-mini`, `gpt-4o-mini-2024-07-18` and the specific
4o, 4.1 and 4.1 mini IDs in `routing._RETIRING`. The gateway and OpenAI adapter
deny these IDs starting at 00:00 UTC that day. A retired pin stops the call
without provider fallback. Pricing rows and historical fixtures remain for
accounting and regression coverage.

`core/runtime/ai/routing.py` now chooses `gpt-6-luna` for unpinned OpenAI
chat, tool and BTD6 calls, OpenAI fallback, setup, settings, log and platform
help, code and moderation assistance, video frame questions, adventure intent
and narration. Adventure invention keeps its independent `gpt-5.4-mini`
selection. Anthropic and deterministic provider defaults are unchanged.
`SETUP_ADVISOR_OPENAI_MODEL` survives for compatibility only. The gateway
already owns actual setup routing and consent.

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
