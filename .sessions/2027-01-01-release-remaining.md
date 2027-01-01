# 2027-01-01 — Release what was left

> **Status:** `complete`
> **📊 Model:** Claude

## What happened

#3009 releases #2884 (role checks after an expiry) and the dependency updates with green checks
(#2783, #2785, #2786, #2787, #2788, #2886) in one worker restart. #2884 conflicted with the newer expiry code.
Both sides are kept: the newer deadline check on deletion and the fresh member read before batch planning.

## Still open, with the reason

- **#3000 (contains #2960 to #2999 of the role stack):** a regression. With "replace the previous tier", the default for time
  roles, `compute_assignments` no longer removes the old tier. Same member, same rules: `main` adds Veteran and removes
  Regular, #3000 adds Veteran and keeps Regular. It also pauses rules saved without a role ID; how many servers that
  touches is not known. Fix the first and count the second before release.
- **#2971, #2973, #2983:** built on that stack.
- **#2889, #2891, #2893, #2894:** every test they add is already on `main`. Only the PRs are still open.
- **#2733 to #2735, #2740, #2760, #2770, #2809, #2812, #2818, #2834, #2836:** AI funding and model retirement drafts from before
  #2844 and #2858. #2770 conflicts with `main` in 13 worker files, #2836 in 5.
- **#2780, #2781, #2782, #2784:** their own checks fail.

## Verification

Codex reviewed `628de5e4` and found nothing. Full suite and the database tests pass locally. Not tried in Discord.

## Context delta

- **Needed but not pointed to:** the default of `time_roles_stack` is off, which is what turns #3000 into a regression.
- **Decisions made alone:** #3000 stays open despite the instruction to release everything, because of the defect above.
- **⚑ Self-initiated:** none

💡 Session idea: pin the two stacking settings with a test through the real caller, so a rewrite can't ignore them quietly.

## ⟲ Previous-session review

The first release of the day (#3008) went live without errors, and its card named the cause of the pile-up. It left the
role stack for "the next release" before anyone had run it, which was too early to promise.
