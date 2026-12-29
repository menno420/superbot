# 2026-12-29 — Role selection and recovery

> **Status:** `complete`
> **Run type:** manual

## Scope and evidence

Member changes share the existing member turn. Fetch fresh membership inside
that turn, reject stale picks, preflight the complete change and attempt to
undo partial Discord writes on failure. Discord cannot guarantee atomicity.
53 focused tests passed locally against the service overlay.
Integrated #2845, #2846 and #2847 for one coordinated restart. See their
cards for individual checks. CI and live release evidence belong to the
coordinator review. No provider, funding or schema changes.

## Unique mode follow-up

With two accounts on 1b09d977 the other profile showed just the latest
role after each swap. Discord retained both highlighted emoji. Removing
the latest left no role. The old emoji had to be toggled before reuse.
Explain that distinction when choosing and saving Unique. This avoids
creating extra remove events and needs no additional permissions.
343 focused tests passed locally, one database case skipped. Release with
the threshold branch after CI. Coordinator owns live verification.

## Role pack review

Live Create → Role Packs → Notifications opened a private picker with no
route to another category except dismissing it and starting over. Source
showed choosing names committed them immediately. Add Back to packs on
both screens and a review before catalogue writes. Confirm rechecks Manage
Roles and replaces the prompt with a receipt. The custom-name path stays
separate. Local overlay 354 passed, one database case skipped. This
includes Back, repeated confirmation, revocation and draft handoff.

## Private builder follow-up

A fresh AI tester proposed /role. Discord ranked a giveaway first. The
tester then chose /community → Roles → Role Menus → New menu → Start empty.
The coordinator relayed UI choices and operated both clients. This was
a simulated first use. Both selected roles appeared, and One clearly
explained swaps. Words rejected a new title twice as out of date, before
and after setting One. Discard returned to the original single menu.

A retained listener from another screen reproduced a false replacement.
Check the current private message and its component IDs, preserving the
recorded replacement check, permission check and draft snapshot. Local
overlay 355 passed, one database case skipped. Repeat live after release.

The same rejection occurred in a public prefix editor on Change → Words
before saving. Discard left the post unchanged. Apply the same visible
control check to both routes. Partial control matches remain rejected.
