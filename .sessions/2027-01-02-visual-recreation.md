# Visual recreation and game corrections · 2027-01-02

Codex on Windows, GitHub connector. Reviewed previous vision routing and production diagnostics. The parser missed explicit recreation requests. Image decoding succeeded. No change to moderation or source permissions.

## What changed
Explicit recreation requests now use the same reference checks and generation tool as Draw this. Missing references request a new upload. Current images take priority over old guesses and refusals. Game retries acknowledge corrections without repeating unsupported terms and prefer supported strategy suggestions.

## Verification
Eight failures reproduced before the change. All 135 focused cases passed in a local fixture with refreshed AI modules. Runtime Ruff clean. Independent review covered tool and reference gates. Added protection against repeat advice for partial reads. No production data, schema, policy or setting changes. No paid calls. Model wording still needs live acceptance. A watched merge redeploys the worker.
