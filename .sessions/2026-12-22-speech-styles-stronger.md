# 2026-12-22 — PR #2508 checked live, and speech styles that always show

> **Status:** `complete`
> **Run type:** owner-directed follow-up: verify the merged change in Discord, fix what it made worse

- **📊 Model:** claude · opus-5 · high · code
- **📍 Venue:** owner laptop (Windows), the owner's alt account in Discord

## Order

Owner: merge #2508 "and then verify if the behavior is changed as expected".

## Live results (deployed bot = `029d9bc8`, test servers A and B, as server owner)

| Journey | Before #2508 | Now |
|---|---|---|
| Start Setup, first press, in a new server | Timed out | Opens step 1; no #economy-log appears on joining |
| `!help block a word` | Nothing found | Finds it; the button opens it |
| Self-roles → Back | Error every time | Works |
| `!giveaway` | No button | Turn giveaways on, then Start a giveaway |
| AI for an owner below the minimum level | Silent | Answers (minimum 5, owner level 2) |
| `!uwulock server pirate 2` | 10 minutes | 2 minutes |
| Second ticket at the limit | Refused after the form | Refused before it, with a link |

Not tested: an ordinary member, the level-up announcement, transcripts, timed access.

## Found and fixed

The phrase tables of #2508 left more messages as typed than the old lists did: of 20 everyday sentences,
UwU 8 (was 2), Pirate 8 (was 4), Gangster 16 (was 14). A locked member seemed to have escaped. From
Standard up, a sentence without a word to swap now gets an opening or a closing line; all three are at 0.
The setup summary read "Give your helpers the <@&None> role" when the moderators step was skipped and
the Staff role was made at the help desk. It now names the role that was made.

About speech: sad, very short and all-caps messages may still stay as typed, and Light stays light on purpose.
