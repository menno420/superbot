# Idea — a live-walkthrough bug-class checklist, distilled from the setup-fix cascade (2027-01-02)

> **Status:** `ideas` — capture only, **not approval, not a plan**. Source + binding contracts win.
> **Subsystem:** cross-cutting (workflow / member-experience). Captured by the band-#3030
> reconciliation pass.

## The observation

Band-#3030 (16 PRs) shipped one unified Setup wizard (#3021) and then **eight sequential PRs
(#3023–#3030)** whose bodies all say some version of *"fixes from walking the wizard live on a new
server"* / *"live retest of #3023."* Each fixed the next defect that only surfaced when a human
actually clicked through the flow:

- a permission dead-end that asked for Administrator instead of the minimal set (#3023)
- a "check my setup" reading a different settings key than the one the suggestion wrote
  (`moderation.mod_channel` vs `logging.mod_channel`, #3024)
- suggestions overwriting already-chosen channels instead of filling empty slots (#3025)
- two changes offered for one log (#3026)
- a log channel matched by substring (`"log"` in the name) offered for the wrong purpose (#3027)
- a **Back to step** button disappearing when a preset was picked (#3028)
- a chooser crashing on an **unset** policy value (#3029)
- nested choices opening the wrong message / competing create-bind rows (#3030)

These are not random. They are **recurring bug *classes*** — key-name mismatch, suggestion
clobbering, substring matching, lost-navigation, unset/default crash, second-message violation —
that the house rules already half-name (Q-0291 "update a menu in its own message", the
`settings_keys` constant rule). The cost is that each class was rediscovered **one round-trip at a
time**, across eight PRs and (by the bodies) several live retests, when the first live walkthrough
could have hit a known gauntlet.

## The idea

Distil these into a short, durable **live-walkthrough bug-class checklist** — a single doc under
`docs/operations/` (home next to [`member-experience.md`](../operations/member-experience.md)
"test through SuperBot first") that the owner or an agent runs on the **first** live test of any
new panel/wizard flow, *before* the fix cascade starts. One line per class, phrased as a thing to
try and the failure to watch for, e.g.:

- **Key-name mismatch** — apply a suggestion, then re-open the checker; does it still ask for the
  thing you just set? (the #3024 class)
- **Suggestion clobber** — run suggestions on an *already-configured* server; do they overwrite
  existing choices instead of filling only empty slots? (#3025/#3026)
- **Substring match** — does a channel match by name-substring land it in the wrong purpose?
  (#3027)
- **Lost navigation** — does picking a preset/option remove **Back**? (#3028)
- **Unset/default crash** — does the control crash when the underlying value is unset rather than a
  known default? (#3029)
- **Second message** — does any step open a new message instead of reusing its own? (Q-0291, #3030)

It is *not* more wizard scope (that lives in the setup-platform lane and
[`setup-wizard-onboarding-planner-spec.md`](setup-wizard-onboarding-planner-spec.md)); it is a
**workflow artifact** that turns an expensive serial discovery loop into one upfront pass. The
payoff compounds: every future panel benefits, and several of these classes are exactly the ones
the architecture rules already care about (so a checker could later grow from the list — the
"friction → guard" ladder, Q-0194).

## Why it's worth having

The band is concrete evidence (eight PRs in one day) that the project pays the live-discovery tax
repeatedly. A one-page checklist is cheap, owner-aligned (he *is* the live tester), and reversible.
Dedup-checked against `session-followups-visual-ai-setup-2026-06-23.md`,
`setup-wizard-onboarding-planner-spec.md`, `settings-presets-and-ai-template-advisor.md` and
`wire-level-live-bot-loop-2026-07-02.md` — those are wizard *scope* or live-bot *harness* ideas;
none captures the recurring bug-class gauntlet as a pre-ship checklist.
