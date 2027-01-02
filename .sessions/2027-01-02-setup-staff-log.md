# 2027-01-02 — Setup: the suggested log channels include the staff log

> **Status:** `complete`
> **📊 Model:** Claude

Live retest of PR #3023: after applying the log suggestion, Check my setup still asked for a staff
channel, because the catalogue set `moderation.mod_channel` but not `logging.mod_channel`. Added it, and
rewrote the technical "If you skip this" lines seen on the same walk.

## Decisions made alone

- Both staff logs share `#mod-logs` in the detailed preset; the existing same-name reuse creates it once.

## Verification

- 552 setup tests pass; architecture, consistency, docs, generated-file checks, ruff and mypy pass.
- Live check of the server check follows the merge (result on #2838).

## Context delta

- Needed but not pointed to: `services/server_logging.resolve_log_route` reads `logging.*_channel` only.
- 🛠 Friction → guard: none.
- ⚑ Self-initiated: none.

## ⟲ Previous-session review

PR #3023 said the log presets covered the server check, from the events channel alone. Apply and press
Check my setup before claiming a check is satisfied.

## 📤 Run report

- Did: staff log in the suggestion, plain skip texts.
- Outcome: this PR.
- Run type: owner-directed, live.
- ⚑ Owner decisions needed: none.
- ⚑ Owner manual steps: none.
- ⚑ Self-initiated: none.
- ↪ Next: press Check my setup on the live bot.

💡 Session idea: a test that applies the suggested plan and asserts the server check has nothing to fix.
