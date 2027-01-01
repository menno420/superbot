# 2027-01-01 — Bind role choices to displayed controls

> **Status:** `complete`
> **📊 Model:** gpt-6

## Context delta

- **Needed but not pointed to:** Discord can supply the current message with an old submission.
- **Pointed to but didn’t need:** Previous live fixture permission.
- **Discovered by hand:** Four old choices would remove a role under the new menu.
- **Decisions made alone:** Preserve legacy posts with a private one-shot preview.
- **Flagged for maintainer:** Check both old and newly posted controls on the supervised worker.
- **🛠 Friction → guard:** Exercise stale payloads against a current message, including clear-all.

## 📤 Run report

Held above #2992. New controls bind style, mode, limit and ordered role IDs.
Restore registers both generations. Old controls need an explicit private
confirmation for any change. Compare additions and removals again under
the member turn. No repost or public message edit is needed. A stale ID
without a registered handler can still produce a Discord interaction error.
This is a choice identity check, not a durable grant ledger or channel
permission audit. Cosmetic labels are not part of the role ID contract.
Do not enable the independent route for unversioned controls. No production
action, activation or authorization. The cumulative timer migration remains held.

Local simulation used actual discord.py components and the service with
external calls mocked. Check the draft for CI and review evidence.
