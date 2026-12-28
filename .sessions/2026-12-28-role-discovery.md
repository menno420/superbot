# 2026-12-28 - Role menu entry, drafts and rechecking choices

> **Status:** `ready`
> **Run type:** owner-directed

## Work and checks

Took over #2775 after the owner's handoff. Reconciled the shared publisher with #2778, locked the
editor during save, used fixed validation messages and retained explicit review for staff powers.
The next change connects Help to the specific action and adds a guide, draft revisions and stale-save
checks. See the [role record](../docs/planning/feature-completion/units/role.md) for acceptance gaps.

Before rollout the owner account opened the six command paths and posted the Games template in
isolated QA. Four actions counting the command and template selection once each. No earlier timing
comparison. Offline tests covered direct Help actions in English and Dutch, the permission gates,
the show_menu offer and same-message follow-up with synthetic inputs. No provider trial.

## Release evidence

#2775 merged as 80bc66df. All three Railway services succeeded. The original dropdown
still applied changes after restart. A test account could open the menu with Manage Roles,
then received a private refusal on the same panel after revocation. Delegation removed.
The local full check passed (19,547 passed, 236 skipped, two expected failures). Strict
architecture had zero errors and 35 existing warnings. Final feedback wording, documentation
and validation changes received a focused rerun (291 passed). Signed-in dashboard testing
initially redirected to a cached list predating the test server. No certification yet.

## Context delta

- **Needed but not pointed to:** the alert panel in Files changed when checks show green.
- **Pointed to but didn't need:** no additional Fleet history.
- **Discovered by hand:** the finder discarded menu as filler even for role menu.
- **Decisions made alone:** active chat revisions use the latest unpublished draft for this author,
  server and channel. No persistent chat data. Emoji requests remain on the existing message action.
- **Weak point:** an offline offer fixture cannot prove the live model picked the tool.
- **Friction → guard:** a Help callback test now checks the actual view that opens.
