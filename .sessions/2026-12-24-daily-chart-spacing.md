# 2026-12-24 - Daily chart spacing

> **Status:** `complete`
> **Run type:** owner-directed follow-up

- Model: OpenAI Codex
- Venue: Windows, isolated checkout

## Previous-session review

Production verification of #2603 showed overlapping time and price labels on the daily preview.

## Decisions and changes · PR #2605

Reserve a separate footer line when the lower section is a plot. Keep the existing
row layout, single-point labeling and time intervals. No data collection changes.

## Context delta

- Needed but not pointed to · double plots share the same template as rows.
- Pointed to but unused · changing the price label would lose useful information.
- Discovered by hand · the time label and footer centers were five units apart.
- Improved · regression tests check the separation in both single and multi-point cases.

## Checks and next steps

Both regression cases failed on the previous render. All 26 chart and monitor
tests passed after the fix. Verify the Daily preview in Discord after release.
