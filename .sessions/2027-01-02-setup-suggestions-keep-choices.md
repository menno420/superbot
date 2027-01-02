# 2027-01-02 — Setup suggestions keep the channels already chosen

> **Status:** `complete`
> **📊 Model:** Claude

Walk on an already configured server: **Use all suggestions** offered to move `#mod-log`, `#server-log`
and `#economy-log` to new channels, to move level-up messages, and to fill logs nothing sends to.
Nothing was applied. Suggestions now fill empty slots only, at the one place every suggestion passes.

## Decisions made alone

- A slot that cannot be read gets no suggestion. **Choose** can still replace a channel, shown in Check changes.

## Verification

- 556 setup tests pass, including two new ones; ruff and mypy pass.
- Live check on the configured test server follows the merge.

## Context delta

- Needed but not pointed to: `section_card.call_recommended_ops_builder` is the one path for suggestions.
- 🛠 Friction → guard: the walks used new servers only; the new test holds the rule.
- ⚑ Self-initiated: none.

## ⟲ Previous-session review

PRs #3023 and #3024 added log slots to the suggestion and checked a new server only, which made the
move of an existing channel worse. Walk a configured server too.

## 📤 Run report

- Did: suggestions keep existing channels.
- Outcome: this PR.
- Run type: owner-directed, live.
- ⚑ Owner decisions needed: none.
- ⚑ Owner manual steps: none.
- ⚑ Self-initiated: none.
- ↪ Next: Use all suggestions on the configured test server.

💡 Session idea: run the suggested plan against a configured fake server and assert nothing is replaced.
