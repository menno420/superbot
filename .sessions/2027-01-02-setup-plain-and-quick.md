# 2027-01-02 — Setup: plain words, fewer clicks, no dead ends

> **Status:** `complete`
> **📊 Model:** Claude

Owner, live: try the setup in Discord on a new and a configured server; every step easy to understand,
intuitive and quick. Fixed what the walk on `e146541e` found (PR #3023).

## Decisions made alone

- A permission link (never Administrator) replaces the Manage Messages refusal; the website invite asks
  for the same set, so Discord creates a role an owner can edit.
- Load preset is Advanced only; the log presets also cover the events channel.
- A setup screen buried under later messages is deleted and posted again.
- The staff step keeps its own screen, for the Create a Staff role button.

## Verification

- 722 setup, website and cog tests pass; architecture, consistency, docs, generated-file checks,
  ruff and mypy pass. Codex: 2 findings in round 1, fixed; round 2 clean.
- Live walk on the deployed bot follows the merge (result on #2838).

## Context delta

- Needed but not pointed to: `disbot/data/json/setting_names.json` holds the plain setting names.
- 🛠 Friction → guard: a full button row only failed in tests, not in ruff or mypy; the layout test is the guard.
- ⚑ Self-initiated: none.

## ⟲ Previous-session review

PR #3021 merged the setups but was not walked on a brand-new server first; that walk found a
dead-end first step. Walk a new server before calling a setup change done.

## 📤 Run report

- Did: setup wording, choices on the step screen, permission link, repost, tests.
- Outcome: PR #3023.
- Run type: owner-directed, live.
- ⚑ Owner decisions needed: none.
- ⚑ Owner manual steps: the bot's Discord description still says it is in test phase (developer portal).
- ⚑ Self-initiated: none.
- ↪ Next: live walk; one Continue press once hung about 30 seconds (not reproduced).

💡 Session idea: a test that builds the wizard view for every real section, so row overflow cannot ship.
