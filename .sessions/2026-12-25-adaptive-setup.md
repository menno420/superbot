# 2026-12-25 - Permission-adaptive setup

> **Status:** `complete`
> **Run type:** owner-directed

- Model: OpenAI GPT-6
- Venue: Windows laptop and GitHub. Prepared for review in draft #2618. Do not merge or deploy without current approval.

## Previous-session review

The prior ordinary-member run covered the limited install, economy, poll, reminder,
ticket empty state, Project Moon and private Start Setup denial. This session reproduced
the owner's private Manage Channels dead end and confirmed that the old prefix
wizard exposed setup choices in the public channel. No preset was applied. The
first UTC archive was present and partial. See the [test round](../docs/planning/test-round-plan-2026-12-24.md).

## Decisions and evidence

- Fleet Manager routed implementation here. Based on #2617, independently of draft #2612.
  Use the current usage observer at the direct callback, with scoped interaction IDs.
- The [owner guide](../docs/subsystems/settings-bindings-provisioning.md) explains
  individual access, existing resources, private setup and safe resumption. Each
  Essential Save remains direct. Advanced drafts keep their own review and apply.
- Added mixed Discord permissions, hierarchy, delegation, channel privacy, failed
  reads, reaction polls, restoration, workspace retry, resume and callback tests.
  Focused tests cover private setup, logging, ticket handling and resource provisioning.
  Full run and CI results belong to the checks and review notes on #2618.
- No migration, bot permission changes, private message content, live quota calls,
  release or production database operations. Live evidence is the old worker only.
  The signed-in member tab was reserved by another session. Exercise the new flow
  with a member, a non-owner admin and an owner on an isolated installation after
  release authorization. Verify the denied channel, restored permissions and restart.
- Weak points include stale Discord cache, unselected features outside setup and
  partial observations of legacy direct buttons. The review does not promise that
  every command, provider or future target is available.

## Context delta

- Needed but not pointed to: effective channel overrides and the original ephemeral edit path.
- Pointed to but unused: no production credentials or deploy controls needed.
- Discovered by hand: the advanced draft clear path and the optional workspace cleanup path.
- Improved: updated the ranked plan, coverage matrix and test evidence in place.
- Frictions and guard: Windows shell had no remote Git transport. Compared base blobs
  before using the GitHub connector, retained a draft and disabled automatic merging.

## 💡 Session idea

When an owner rechecks a private review, show only the features whose status changed
since that open review. Keep the comparison in memory, discard it on expiry and never
store Discord permission history.
