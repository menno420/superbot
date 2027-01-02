# 2027-01-02 — Visual recreation and game corrections

> **Status:** `ready`

Codex on Windows, GitHub connector. Reviewed previous vision routing and production diagnostics. The parser missed explicit recreation requests. Image decoding succeeded. No change to moderation or source permissions.

## What changed
Explicit recreation requests now use the same reference checks and generation tool as Draw this. Missing references request a new upload. Current images take priority over old guesses and refusals. Game retries acknowledge corrections without repeating unsupported terms and prefer supported strategy suggestions.

## Verification
Eight failures reproduced before the change. All 354 cases across six suites passed in a local fixture with refreshed AI modules. Runtime Ruff clean. Independent review covered tool and reference gates. Added protection against repeat advice for partial reads. No production data, schema, policy or setting changes. No paid calls. Model wording still needs live acceptance. A watched merge redeploys the worker.

## Context delta

- Needed but not pointed to — check both visual reference resolution and tool selection when a readable upload gets a refusal.
- Stale context — an older local fixture required refreshing the AI dependencies. GitHub CI owns full integration.
- Flagged for maintainer — model behavior and image fidelity need supervised acceptance. The generator receives a description, not a pixel copy.
- Verification — local image generation, picture requests, picture reader, reference context, natural language stage and BTD6 grounding tests. Added regression coverage for unavailable references and partial reads. A worker rollout requires the release preflight.
