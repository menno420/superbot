# 2026-12-21 — level-up messages post once, in the economy log by default

> **Status:** `complete`
> **Run type:** owner-directed fix

- **📊 Model:** opus-5 · high · runtime bugfix
- **📍 Venue:** cloud-container
- **🔗 Session:** [session_01QRypXVZLProfiQaEN9LmEQ](https://claude.ai/code/session_01QRypXVZLProfiQaEN9LmEQ) · "SuperBot Retest 2026-12-21 findings fixes"

## Order

Owner, live, with a screenshot of #economy-log showing each level-up twice ("🎉 Level Up!" and
"🏆 Level Up … (Total XP)"): *"after setting the lvl up channel to the economy log channel, the
messages get send twice, and if I don't set a channel they also get send both in the channel
where you talk and in the log channel … make sure that it's always in the log channel unless
someone changes it, and also that it only sends the lvl up message once"*.

## Found

`cogs/xp/listener.announce_level_up` posted two messages on every level-up:

1. "🎉 Level Up!" went to the level-up channel (`xp.announce_channel`). When that was unset, it
   went to the channel the member was talking in.
2. "🏆 Level Up … (Total XP)" went through `utils.helpers.post_log_embed`, which always posts to
   the economy log channel (`economy.log_channel`).

So a level-up channel pointed at the economy log showed both messages there, and an unset level-up
channel put one in chat and one in the log, exactly as in the owner's screenshot.

## Done

- `announce_level_up` sends **one** embed: "🎉 Level Up!", with the level and the total XP.
  `_level_up_channel()` picks the target:
  1. the level-up channel, when it is set and still exists;
  2. else the economy log channel;
  3. else (neither is set) the chat channel, so a server with no channels configured still sees
     level-ups.
- The separate `post_log_embed` copy is removed. The listener no longer imports it; economy's own
  log posts are unchanged.
- `cogs/xp/schemas.py`: the level-up channel hint now says that unset means the economy log.
  Committed site data was re-exported.

## Verification

- `tests/unit/cogs/test_xp_levelup_once.py`, 5 tests:
  - unset → one post in the log;
  - set to the log → one post;
  - own channel → one post there and none in the log;
  - a deleted channel → the log;
  - nothing set → chat.

  All five fail on `d177227` (before the fix) and pass after it.
- `python3.10 scripts/check_quality.py --full`: exit 0 (14264 passed, 49 skipped, 2 xfailed, mypy
  clean). `python3.10 scripts/check_architecture.py --mode strict`: exit 0.

## Review

- **Codex round 1** (on bf5317b): "Didn't find any major issues". One round.
- `do-not-automerge` was applied before this flip; the PR is merged by hand on green.

## Re-check

In a server with an economy log channel and no level-up channel: chat until someone levels up.
Exactly one "🎉 Level Up! … (Total XP: …)" appears, in the economy log, and none in chat. Then set
a level-up channel: the next level-up appears there only.

## Close

Flipped `complete` after the Codex verdict on bf5317b.
