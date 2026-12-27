# 2026-12-27 — Protect renewed temporary roles

> **Status:** `complete`
> **Run type:** manual

- **📊 Model:** GPT-6
- **📍 Venue:** GitHub cloud

Check for a renewed or superseded grant between the expiry scan and Discord removal. Separate from role thresholds and Adventurer onboarding.

## Evidence and recovery

The upsert keeps the grant id. A scan followed by renewal used to let the sweep remove the renewed role and delete its row. Recheck the deadline with the original cutoff after taking the existing member turn. Keep a missing member pending when the guild cache is incomplete. Keep failed removals retryable. Regression tests interleave grant persistence and expiry with synthetic transports.

No migration. Revert this branch for code rollback. Live acceptance after approval should renew one disposable temporary grant as it lapses, then check one final expiry and audit. No live actions here. Manual role ownership after independent assignment and recovery from Discord success followed by a failed grant insert remain open. No automatic revocation on ambiguous ownership.

## Context delta

- Needed but not pointed to — the member turn is reusable outside rewards.
- Pointed to but unused — scheduled send recovery works separately.
- **⟲ Previous-session review** — preserve deliberate self-pick supersession.
- **🛠 Friction → guard** — exercise the same grant id after renewal.
- **Candidate rule:** none.

## 📤 Run report

- **Outcome:** partial
- **Shipped:** #2725 ready for review pending checks
- **Run type:** manual
- **⚑ Owner decisions needed:** none for this change
- **⚑ Owner manual steps:** review
- **⚑ Self-initiated:** none
- **↪ Next:** check the Actions run, then supervised expiry and renewal.
