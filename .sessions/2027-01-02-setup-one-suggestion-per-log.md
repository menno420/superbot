# 2027-01-02 — Setup offers one channel per log

> **Status:** `complete`
> **📊 Model:** Claude

Live check of PR #3025 on a configured server: existing channels stayed, but two logs were offered both
`#economy-log` and a new `#bot-logs`. The Log channels suggestion now uses the existing channel the
Channels step found, so both offer one identical change, stored once.

## Decisions made alone

- An existing fitting channel wins over making a new one.

## Verification

- 557 setup tests, ruff, mypy, architecture and consistency checks pass.
- Live check on the configured test server follows the merge.

## Context delta

- Needed but not pointed to: draft rows are unique per operation kind and slot (`utils/db/setup_draft.py`).
- 🛠 Friction → guard: the new test holds one offer per log.
- ⚑ Self-initiated: none.

## ⟲ Previous-session review

PR #3025 fixed the moves of existing channels; only a live walk showed the double offer.

## 📤 Run report

- Did: one suggestion per log.
- Outcome: this PR.
- Run type: owner-directed, live.
- ⚑ Owner decisions needed: none.
- ⚑ Owner manual steps: none.
- ⚑ Self-initiated: none.
- ↪ Next: Use all suggestions on the configured test server.

💡 Session idea: let the channel picker ignore a channel already used by another feature's log.
