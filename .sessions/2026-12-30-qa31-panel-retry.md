# 30 December — Recover from a server cache miss

> **Status:** `complete`
> **📊 Model:** gpt-6

## Context delta

- **Needed but not pointed to:** A negative guild lookup can also mean the gateway is still reconnecting.
- **Pointed to but didn't need:** No authority, worker, invitation or credential changes.
- **Discovered by hand:** During the approved worker restart the role menu page said to install an already-present bot. A refresh restored all menus.
- **Decisions made alone:** Offer retry before conditional installation guidance. Leave edits unavailable.
- **Flagged for maintainer:** A cache miss alone cannot certify whether a server has the bot.
- **🛠 Friction → guard:** Exercise missing guild and missing member responses with no settings reads or editing.

## 📤 Run report

- **Did:** Checked four render combinations before and after the change. **Outcome:** partial
- **Shipped:** Candidate only at preparation. Manual supervised discovery and isolated template checks.
- **Run type:** manual
- **⚑ Owner decisions needed:** None
- **⚑ Owner manual steps:** None
- **↪ Next:** Check dashboard CI, review, deployed panel and normal authenticated access. Avoid an extra worker restart to induce the transient state.

## 📊 Telemetry

| Metric | Value |
|---|---|
| PRs merged this session | 0 |
| CI-red rounds | 0 |
| Repo-rule trips | 0 |
| New ideas contributed | 0 |
| Ideas groomed | 0 |
