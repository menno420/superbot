# 2026-12-22 — database backups moved out of this public repo

> **Status:** `complete`
> **Run type:** owner-directed fix

- **📊 Model:** claude · opus-5.6 · high · ops
- **📍 Venue:** owner laptop (Windows)

This repo is public, so the weekly backup artifact with member data could be downloaded by any signed-in
GitHub user. The backup now runs in the private repo `estate-backups`: 1.1 MB instead of 375 MB, restored and
compared on every run. First live run 2026-12-22: 106 tables, 39,327 rows identical.

Removed `backup-db.yml` here. Still open, needs the owner's yes: deleting the 16 old public artifacts.
