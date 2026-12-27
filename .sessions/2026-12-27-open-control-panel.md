# 2026-12-27 — The live control panel is open

> **Status:** `complete`
> **Run type:** owner-directed

- **📊 Model:** claude · opus-5.6 · low · feature build
- **📍 Venue:** owner laptop (Windows), Railway and Discord in the owner's Chrome.

## ⟲ Previous-session review

The changelog session named the owner's 15 minutes for this step in advance, which was right about the settings. It did not
say that Chrome was signed in to his test account, which cannot open SuperBot's application. Improvement: a step that needs
the owner names the account as well as the time.

## What was done

Step 5 of [the plan](../docs/planning/website-stages-ai-help-plan-2026-12-26.md).

- **In Railway, on `superbot-panel` only:** the five login settings. `CONTROL_API_TOKEN` is a reference to the one of
  `worker`. The owner put in both secrets himself. In Discord the panel's address was added to the redirects.
- **In this PR:** the login cookie gets `secure` when the redirect address is https, with a test; the dead address in
  `dashboard/README.md`; the plan, the deploy notes and the changelog.

**Seen live, before this PR**

- The owner logged in and saw his servers.
- In the Acceptance server the time for a turn in Duels went from 60 to 75 on the site and Discord showed 75. Set back to
  60 in Discord, the site showed 60.
- His test account logged in with a temporary administrator role and could save. After the role was deleted, the same save
  was refused by the bot: "you are not allowed to change this here". After a reload it saw no settings.

## Context delta

- **Discovered by hand:** the panel already turns away a server that is not in the login list, so opening its address proves
  nothing about the bot. Taking the rights away after login does.
- **Discovered by hand:** the switched-off `control-plane` logs in through the same Discord application. Its secret is old now.
- **Not covered:** whether Discord showed its Authorize screen at the test account's first login; only the owner saw it.

## 🛠 Friction → guard

The new test fails when the live login cookie loses `secure`, or when a local http login would get it.

## 💡 Session idea

A "Read my servers again" button on the panel's server list. A new administrator now has to sign out and in.

## 📤 Run report

- **Did:** the above.
- **⚑ Self-initiated:** none
- **⚑ Owner decisions needed:** none
- **↪ Next:** the plan's remaining steps; `NEXT-TASKS.md` sets the order.

## 📊 Telemetry

| Metric | Value |
|---|---|
| New ideas contributed | 1 |
| Ideas groomed | 0 |
