# 2026-12-27 — Supervised overnight release and foundation review

> **Status:** `complete`
> **Run type:** owner-directed

- **📊 Model:** gpt-6.2
- **📍 Venue:** ChatGPT cloud workspace; GitHub and Railway connectors

## Scope and evidence

Fleet Manager routes SuperBot to the live production repo. Main was ca2a3b25ae9f0cb70a4966a40d9ca71690bbb3d1 at orientation: #2726 added the owner-directed filters/reply-pack plan after the overnight combined tree, with no runtime changes. #2644, #2711 and #2722 were already merged. #2724 remained closed and unmerged. Only four review PRs were open; main's claims directory held README only. The owner explicitly authorized incremental merging after checks and selected a new isolated server for acceptance.

- #2717 exact head a12fa5170c334603c76fbfb9bd8a04067608c845: all relevant CI green; merge 5bc004a53964c5dbd4b08210931540969a415805. Railway worker 192c306d-3022-48d1-b07a-6d7ef2fe0d5e, panel 95f8a28e-6279-498b-9bd3-ada306e94f9c, site 700cca2f-44e6-4b37-93bd-57e0f88eb52a SUCCESS. Login and healthy startup observed.
- #2712 exact head 5df797117b024fbc07c2775733d32621323acdc7: Code Quality/CodeQL/conflict guard green; merge 6b8b7841aa170422d2a326a06d4fbf184ac83f75. Worker f652375b-baa4-41ef-b2f5-483079cda67d SUCCESS; site/panel skipped by watch filters. Login and healthy startup observed.
- #2723 amended head 145ff1dccf1fd320428f53179fb269f74d5c43d9: stop dispatch and require fresh review after unconfirmed retirement of a committed draft row. Regression added. CI 52088078705: 18,416 passed, 234 skipped, 2 xfailed, 48 warnings; typing, PostgreSQL, Dashboard CI, CodeQL/conflict guard passed. Merge f9792fcab986283d1b28ec831d3d48c29249e446. Worker bdb632b5-556e-49c4-bcd6-5e88ac02ff9a and panel b7aa865d-9a7d-4068-ac86-0d71e53aae21 SUCCESS; site skipped. Login and healthy startup observed.
-  #2725 amended head f52fb1744a28ed5da10e82fd327afc9ed5ed1360: role-menu Discord mutation and temporary-grant retirement share existing per-member turn; regression interleaves in-flight self-pick and expiry. CI 52088902610: 18,418 passed, 234 skipped, 2 xfailed, 48 warnings; mypy 1,149 source files, PostgreSQL, CodeQL/conflict guard passed. Merge c3c944cdf3b64b850f7944c6c6f2410c01661bab; worker b2f4df37-f505-4d19-a1fd-5995901b0eb4 SUCCESS; site/panel skipped. Bot login and healthy startup observed; 116 sampled lines, 0 error-level.

The repo's original overnight four-way test is historical evidence, not a fresh test on the amended final release. Results above distinguish checked PR heads, production deploys and live feature tests. No feature or guild settings enabled. No paid provider request, database configuration or production data edit. PR conversations carry individual evidence.

## Remaining risks and acceptance cases

- Welcome: non-atomic writes can race another surface; destination-first and readback prevent false completion but do not make a transaction. Existing farewell and entry role can resume on enable; paused DMs are blocked in Essential Setup until separately reviewed, dashboard explicitly warns. Test destination and role readback, denied embed/file permissions, permission loss, stale screen, DM/farewell/entry-role behavior, actual join/leave.
- Setup: compare Essential, Advanced, dashboard and individual settings, including lost-response, interrupted application, stale confirmation, revoked delegate and retry after known committed state. Verify audit, reload and effective state before replay. Do not equate event emission or a saved setting with actual delivery.
- AI consent: verify private preview with zero selected/public-only, cancellation, duplicate/inaccessible names, policy off and revocation, deterministic suggestions, stale preview; external call requires explicit consent and provider authorization. Cache visibility cannot be transactional; public count/postability may change after snapshot. Legacy slash option metadata may need existing forced sync if Discord path-only auto-sync misses it.
- Fishing and role guidance: English/Dutch create/rename, ordinary member and delegated Manage Roles, public prefix fish destination only when explicit, admitted, visible and usable; restricted/no-energy/hidden destinations should not be advertised. Generic unverified links removed. No slash/general destination claim.
- Temporary roles: renewal immediately before expiry, permission loss and restoration, self-role selection and expiry, absent member cache. Already-held no-op selection and independent Discord changes cannot establish permanent ownership; Discord success plus DB failure still needs reconciliation. Avoid changing existing progression or Adventurer state.
- Priorities for follow-up: shared effective state/readiness; returning-server assessment; complete Welcome parity; action-specific dashboard authority; durable interrupted writes and role ownership reconciliation; automation recovery; member discovery. Preserve existing plan ranking.

## Context delta

- **Needed but not pointed to:** raw PR mergeable_state distinguishes a pending calculation from the compact connector's false. Railway watch-filter skip is not a failed deploy.
- **Discovered by hand:** per-member lock previously began only at role grant retirement, leaving the preceding Discord self-pick outside it; an uncertain draft retirement should stop dispatch rather than only warn.
- **Decisions made alone:** released independently green #2712 ahead of #2723 while its safety amendment ran checks. Retained the original architecture, no new lock or migration.
- **Flagged for maintainer:** no direct local checkout (TLS chain failure), no local formatter, CI was the execution environment; the first role amendment failed formatting, fixed from CI's precise diff. Local Windows Discord Desktop and Chrome controls unavailable; actual acceptance not performed.
- **🛠 Friction → guard:** regression tests added for unconfirmed draft retirement stopping the batch and self-pick in flight sharing the expiry turn. No gate weakened.

## 📤 Run report

- **Did:** reviewed overnight work, amended two PRs and released verified changes · **Outcome:** partial (live acceptance outstanding)
- **Shipped:** #2717, #2712, #2723 (with amendment), #2725 (with amendment); all production deployments verified, no features enabled.
- **Run type:** manual
- **⚑ Owner decisions needed:** none for the approved release; live provider call needs explicit approval if exercised.
- **⚑ Owner manual steps:** connect the Windows computer for supervised Discord Desktop/Chrome testing, or create a fresh isolated server and invite SuperBot for assisted testing.
- **⚑ Self-initiated:** none
- **↪ Next:** new isolated test server, run the acceptance cases above before further expansion; preserve newer Claude work.

## 📊 Telemetry

| Metric | Value |
|---|---|
| PRs merged this session | 4 |
| CI-red rounds | 1 (Ruff format) |
| Repo-rule trips | 0 |
| New ideas contributed | 0 |
| Ideas groomed | 0 |
