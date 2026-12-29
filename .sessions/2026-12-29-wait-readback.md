# 2026-12-29 — Dashboard server wait readback

> **Status:** `complete`
> **Run type:** owner-directed · coordinator release required

## Previous-session review

[Chat wait](2026-12-29-chat-wait.md) deliberately preserved existing typed
waits. On 32328d49 an administrator saw 30 seconds in Discord and an editable
15 seconds on the dashboard. The dashboard only read the scalar default.

## Implementation and verification

The administrator settings response now reads the same server policy as
Discord AI home. A server with no policy uses the application default.
A typed zero is preserved, including when AI is off. Channel and category
rules do not change this server input. An unreadable wait suppresses this
editor alone. No write, migration, access change or policy modification.

Connector review. Added control API and page cases for preserved, zero,
new and unavailable states. Coordinator owns CI and release. On the deployed
revision compare Chat wait to the dashboard, refresh both and confirm a
channel exception remains distinct. No private records or live activity here.

## Context delta

- **Needed but not pointed to:** the website receives scalar metadata from the worker.
- **Pointed to but didn't need:** migration changes.
- **Discovered by hand:** AI home distinguishes failed read, missing policy and explicit zero.
- **Decisions made alone:** hide the input on read failure and keep other settings available.
- **Flagged for maintainer:** confirm worker and dashboard revisions separately.
- **Improvement:** compare old typed settings with new defaults in both editors.
- **🛠 Friction → guard:** a returning server fixture now disagrees with its scalar default.

## 💡 Session idea

Include the actual HTML input in cross-surface settings checks.

## 📤 Run report

Combined #2832 with main 32328d49, retaining its role and diagnostics changes.
First CI passed 303 dashboard tests. The demo fixture lacked its typed wait.
Give it the application default and keep scalar provenance where values match.
Recheck CI before supervised owner acceptance.

## 📊 Telemetry

| Metric | Value |
|---|---|
| PRs merged this session | 0 |
| CI-red rounds | 1 |
| Repo-rule trips | 0 |
| New ideas contributed | 0 |
| Ideas groomed | 0 |
