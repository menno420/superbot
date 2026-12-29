# 2026-12-29 — Move off the models OpenAI retires on 14 January

> **Status:** `complete`
> **Run type:** owner-directed change

- **📊 Model:** sonnet-5.6
- **📍 Venue:** Claude Code on the owner's Windows laptop

## Arc

Text answers on OpenAI now use `gpt-6-luna` (#2844). A retiring model named by a variable or a
server's stored setting is answered by Luna without changing what is stored. The fight and portrait
safety questions keep the model they were measured with and are refused from 14 January. Codex found
two gaps before merge (fine-tuned IDs, SDK retries across the cutoff); both are fixed with tests.

## ⟲ Previous-session review

The held drafts had already worked out the cutoff list and the Luna request shape, which saved most
of the research. They had stayed unmerged while the date came closer: a retirement fix is easier to
land when it is not bundled with funding and answer levels.

## Context delta

- **Needed but not pointed to:** `parity/goldens/ai` prints model names, so a default change edits it.
- **Pointed to but didn't need:** live service controls.
- **Discovered by hand:** `black` and `isort` are gone; `ruff format` owns formatting.
- **Decisions made alone:** answer retiring stored pins with Luna instead of letting them fail; close
  the two safety questions at the cutoff rather than move them to an unmeasured model.
- **Weak point:** no real Luna call has been made. `!ai routing` can still show a stored retiring
  name although Luna is what gets sent.

## 💡 Session idea

A weekly check that compares every model name in `disbot/` with the provider's deprecation page.

## 🛠 Friction → guard

Database tests and some time-zone tests cannot run on this laptop, so failures had to be compared
with unchanged `main` by hand. `none` shipped.

## 📋 Run report

- **Did:** replaced retiring defaults, mapped stored and configured choices, closed two checks at the cutoff.
- **Outcome:** offline tests with fake clients. No live call.
- **Owner decisions needed:** whether to pay about a cent to measure Luna for portraits before 14 January.
- **Rollback:** revert the merge before 14 January. After that date the old models do not answer.
- **Next:** the live checklist on #2838.
