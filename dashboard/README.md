# SuperBot control panel

The website where a server administrator changes SuperBot's settings, a **second Railway service** next to
the bot. The developer pages it began as are still here, in the menu of the bot's owner only (they hold
no secrets, so their addresses still open). Its first design:
[`docs/planning/developer-dashboard-plan.md`](../docs/planning/developer-dashboard-plan.md).

## What it shows

| Page | Source |
|---|---|
| `/` | Front door: sign in, or look around in the demo |
| `/admin`, `/admin/{server}` | Your servers, and everything you can change in one |
| `/admin/{server}/setup`, `/demo/setup` | The first setup, one step at a time: welcome, staff, spam, a log ([below](#the-first-setup)) |
| `/admin/{server}/channels` | What works in each channel, and choosing it ([below](#the-channels-page)) |
| `/demo`, `/demo/channels` | The same pages for a made-up server (`data/demo.json`, from `scripts/export_site_preview.py`). No login; the page keeps changes to itself. |
| `/functions` | Bot-function catalogue (from the subsystem registry) |
| `/commands` | **Cog & command explorer** — every cog's commands, each badged prefix/slash and whether it's button-backed (a panel action or opens a view); live search + filters (`scripts/scan_commands.py`). |
| `/aliases` | **Suggest a command alias** — pick a command, propose an alias, get a live collision check against every command/alias/synonym, a prefilled GitHub issue, and a paste-ready `synonyms.py` snippet (`scripts/scan_synonyms.py`). Client-side; no backend yet. |
| `/settings` | **Settings catalogue** — every per-guild setting key, grouped by owning subsystem, with live filter. Typed settings also show their **type, default, hint, and enum choices** from the bot's `SettingSpec`s (`scripts/scan_settings.py` + `scripts/scan_setting_specs.py`). Names + metadata only, never a stored value. |
| `/access` | **Permissions & access map** — the visibility-tier ladder + which subsystems each tier can see. A faithful static mirror of `disbot/utils/visibility_rules.py` (`scripts/scan_access.py`). Visibility, **not** execution. |
| `/ideas` | Idea backlog (from `docs/ideas/`) |
| `/bugs` | Bug board (from `docs/health/bug-book.md`) + a "report a bug" CTA |
| `/updates` | Updates feed (from `.sessions/` logs) |
| `/env` | Env-var **usage map** — each variable → every file/line that reads it, required/optional, by layer. **Names + locations only, never values** (`scripts/scan_env_usage.py`). |
| `/healthz` | Liveness probe (JSON) for Railway |

## Decoupling

This app **never imports `disbot/`.** It reads only `dashboard/data/dashboard.json`,
produced by `scripts/export_dashboard_data.py` (pure stdlib — which calls the equally
pure-stdlib `scripts/scan_env_usage.py` for the env map and `scripts/scan_commands.py` for
the command explorer). The bot and its Railway service are completely independent of this one.

## Secrets safety (the `/env` map)

The env-var map is **static analysis** of the bot source: it surfaces variable *names*
and the *code locations* that read them — it never reads, stores, or renders a secret
**value**, and it never opens an `.env` file. Railway stays the single source of truth for
the values; managed value editing (behind owner login, masked) is a later Phase 3 slice.

## Control panel (Discord login + live editors)

A **free, multi-user control panel** (`/admin`): sign in
with Discord, pick a server you administer, and edit its **settings**, **help appearance**, and
**feature switches** — applied live. The switches show what the bot itself works out: a feature that is off
because its menu is off says so. Every write goes to the **bot's control API**
(`disbot/control_api.py`) over Railway's private network, and the **bot** resolves the live member and
writes through its existing **audited seam** (settings/help/routing). The website never writes the DB
and never decides permissions — the browser's identity claim is re-checked by the bot on every edit.

**In plain words.** The bot answers with its own names (`warn_threshold`); `data/plain_settings.json` gives
each setting the name, the explanation and the search words a server owner uses, and `plain.py` joins the
two. A test fails when the bot has a setting without them. Channels and roles are picked by name. "Needs
your attention" lists what is switched on but can not work (raid protection without a staff channel).

### The first setup

The same steps as `!setup` in Discord, as far as the website can save them (`plain.py`, `_SETUP`). A step saves only what
changed, one setting at a time and its main switch last, so a refusal halfway never leaves something on without its channel.
The help desk is not here: the bot makes private channels for that, in Discord.

Where a feature posts (the log, level-ups, prizes) is not a setting in the bot but a binding. `disbot/services/channel_slots.py`
says which ones an owner may choose, and refuses a log channel that members can read. The page gets them between the
settings, marked `slot`, and they are saved through `/control/channel`.

### One switch per feature

The server page has one list. Each feature is there once, with one switch and its settings underneath. `plain.features` works
out what it shows: On, Off, or "On, but not finished" with what is missing and **Fix it**.

- The bot keeps "off" in two places: the choice for the commands of a feature, and for some features a main setting. Which
  setting is the switch is in `disbot/services/feature_switch.py`, and so is what a press writes (`/control/feature`).
- A new feature with a main setting belongs in `OWN_SWITCH` there; a test says when it is missing.
- Filters, the log, Welcome and Member counts go on while their commands are off. The list then says On, with **Fix it**.

### The Channels page

See each channel and category, what works there and through whose choice, and switch a feature on, off or back to the
same as above. Ready-made types (`disbot/services/channel_types.py`) show what they change before they are used, and the
browser remembers what was there before, to put it back.

- The page reads `/control/routing/places` and writes one place at a time to `/control/routing/place`. The bot keeps
  only what differs, in one transaction with one audit line.
- **Protection can not be switched off for a channel here.** The bot refuses it and the page does not offer it.
  Automatic filters have a page of their own for that, below.
- AI answers have their own choice (`/control/ai/place`); a type never changes it.
- `assets/channels.js` works out the same answer as the bot, for the preview and the demo.
  `tests/unit/dashboard/test_channels_page.py` compares the two; change them together.

### The history page

Who changed what in a server, here and in Discord, with Undo. It reads `/control/history`; Undo goes to
`/control/history/undo`.

- The bot makes every line ready to show, names included (`disbot/services/change_history.py`). The page only draws it and
  works without its script, which adds the reader's own time zone and the days.
- An answer of 409 means that the same thing was changed again. The page then asks, and sends back what was `seen`, so
  that somebody agrees to overwrite only what they have read. The live Filters shortcut opens History.
  The demo can reverse its local choices because it never saves.
- To add a kind, support display first. Before enabling Undo, map the exact target in
  `services/change_history.py` and join `utils.db.change_history.history_transaction` in the owning writer.
  Compare uncached state under lock, including every touched key and the absence of an override.
  Check authority again and write the linked row before commit. Send notifications afterwards.
  Ordinary edits still record History best effort. A saved row cannot prove Discord delivery.
- AI channel and category mode rows point to Channels pending an atomic policy write with GPT Cloud.
  Never restore them by resubmitting a stale form. No migration for #2761.

**Caps example.** Discord's filter panel and the website's settings endpoint both call
`SettingsMutationPipeline.set_value` for the server percentage. The schema checks the bounds,
the pipeline checks capability, and the settings writer commits the value and audit before cache
invalidation. For one channel, both paths use `message_filters.set_values` and the place validator.
Removing that override resumes category, then server inheritance. The website additionally requires
administrator access for place edits and History. The worker resolves the actor in the selected guild.
A mixed place request can still save numbers before a switch fails. Reload and inspect both entries
before retrying. Do not treat successful storage as proof that moderation is enabled.

### The filters page

Which automatic filters work where, for the whole server and for each channel or category. It is the only place on the
website for this; the server page has the switch and a link (`plain._FILTER_PAGE`).

- It reads `/control/filters`. A choice for one place goes to `/control/filters/place`, a word to
  `/control/filters/words`, a list of the server's own to `/control/filters/list`, anything else to `/control/settings`.
- A server's own word lists come as filters too, with the feature `word_list`, the key `list:<id>` and their `words`.
- `disbot/services/message_filters.py` decides, for the bot, `!automod` and this page. The choices are rows next to the
  feature choices, under `filter:`; a channel type can not touch them.
- "Channels the filters skip" is older and keeps working. The first choice for such a channel writes down what the list did
  there and takes the channel off it.
- A place can also have its own action and numbers (`services/filter_places.py`, `values` in the answer). The nearest one
  wins too. `Filter.place_settings` says which; a filter that looks across channels has only its action there.
- "Links to this server" is a part of Invite links (`Filter.within`): it only works where that filter does, and does the same.
- `assets/filters.js` works out the same answer for the page and the demo.
  `tests/unit/dashboard/test_filters_page.py` compares the two; change them together.

### The role menus page

Menus where members pick their own roles ("autoroles"), with the menu itself beside every choice (Q-0291).

- It reads `/control/role-menus` and sends one draft to the same address: a new menu, or `menu` to change one. `do` is
  `delete` or `again`. `/control/role-menus/banner` draws the picture above a menu.
- `disbot/views/roles/role_menu_publish.py` checks, makes roles and posts, for `!rolemenu` and for this page. A staff role comes
  back as `staff` until somebody says yes. New roles are made last, so a refusal leaves nothing behind.
- `preview` in `assets/role-menus.js` works out the message. `tests/unit/dashboard/test_role_menus_page.py` compares it with the
  message of the bot; change them together.
- Making many roles takes a while: this page waits 60 seconds, and a missing answer is never called a failure.
- Role menus are not in History yet. The server log has them.

**Live since 27 December 2026** at `https://superbot-panel-production.up.railway.app`.

**Dormant by default.** With nothing configured, `/admin` shows setup instructions and the read-only
site is unchanged. To switch it on, set on this service: `DISCORD_OAUTH_CLIENT_ID`,
`DISCORD_OAUTH_CLIENT_SECRET`, `DISCORD_OAUTH_REDIRECT_URI`
(`https://superbot-panel-production.up.railway.app/auth/callback`), `DASHBOARD_SESSION_SECRET`,
`CONTROL_API_TOKEN` (+ `CONTROL_API_URL` if not the default `http://worker.railway.internal:8080`);
and the **same** `CONTROL_API_TOKEN` on the bot worker. The login session is a small stdlib
HMAC-signed cookie (`websession.py`), sent only over https when the redirect address is https, and forms are parsed with `urllib` — **no** `itsdangerous` /
`python-multipart`, so the app stays verifiable with just fastapi + jinja2 + httpx.

## Submission moderation (owner-gated)

The dev site is also the **moderation home** for the public bot site's `/submit` form. Public
submissions land in a **separate, dashboard-owned** Postgres (the `submissions` table —
`botsite/migrations/001_submissions.sql`, *not* the bot's DB) as `status='pending'` and are
**never shown publicly**. The owner reviews them on the **owner-gated `/admin/moderation`** page
(restricted to `BOT_OWNER_USER_ID`; CSRF-protected; all fields rendered **escaped**) and approves
or rejects each. On **approve**, the dev site mirrors the row to a GitHub issue via
`dashboard/github_mirror.py` using the matching `.github/ISSUE_TEMPLATE/` shape and records
`github_issue_url`; **reject** just flips the status. The **`GITHUB_ISSUE_MIRROR_TOKEN`** (a
fine-grained PAT, `menno420/superbot` only, Issues:write) and the full submissions DSN live
**only here** — never on the public bot site, which holds at most an **INSERT-only** role on that
one table. Full design: the website two-site-split plan
([`../docs/planning/website-two-site-split-plan-2026-06-19.md`](../docs/planning/website-two-site-split-plan-2026-06-19.md)
§2.3 / §4) + the deploy/env recipe
[`../docs/operations/botsite-deploy.md`](../docs/operations/botsite-deploy.md).

**`BOTSITE_URL`** (the public site's address) turns on the links back to it.

## Styles

`assets/app.css` is built from the templates with `python3.10 scripts/build_dashboard_css.py` (needs Node).
Run it when a template uses a new class; a test says when you forgot.

## Run locally

```bash
pip install -r dashboard/requirements.txt
python3.10 scripts/export_dashboard_data.py     # (re)generate dashboard/data/dashboard.json
uvicorn dashboard.app:app --reload              # http://127.0.0.1:8000
```

## Regenerate the data

The committed `dashboard/data/dashboard.json` is a generated artifact. Re-run after the
sources (subsystem registry, ideas, bug book, session logs) change:

```bash
python3.10 scripts/export_dashboard_data.py
```

## Tests

```bash
python3.10 -m pytest tests/unit/scripts/test_export_dashboard_data.py   # runs in CI (stdlib)
pip install -r dashboard/requirements.txt httpx
python3.10 -m pytest tests/unit/dashboard/                              # app smoke (local)
```

The app smoke test is `importorskip`-guarded, so it skips automatically in CI (which
installs only the bot's `requirements.txt`).

## Deploy on Railway (second service)

Deploy as a **second service** in the existing Railway project — the bot's `worker`
service is untouched (it keeps using the root `Procfile` + `requirements.txt`).

1. Railway → your project → **New → GitHub Repo** → `menno420/superbot`.
2. Open the new service → **Settings → Source**: set **Root Directory** to `dashboard`.
   This is essential — it makes Railway build *this* folder (installing
   `dashboard/requirements.txt`, **not** the bot's deps) and run `dashboard/Procfile`.
   With the repo root as the directory, Railway installs the bot's requirements
   (no FastAPI) and the service fails to start.
3. **Start command:** taken from `dashboard/Procfile`
   (`uvicorn app:app --host 0.0.0.0 --port $PORT`) — no need to set it by hand.
4. **Healthcheck path** (optional): `/healthz`.
5. **Environment variables:** none required — the read-only MVP serves the committed
   `dashboard/data/dashboard.json` (no DB, no secrets, no API keys). Later phases add them.
6. **Networking → Generate Domain** for a public URL.

Redeploys automatically on push to `main`. To refresh the displayed data, regenerate
`dashboard/data/dashboard.json` and commit it.

> **Note:** the dashboard intentionally has **no `static/` directory** — the repo's root
> `.gitignore` ignores `static/`, so a file there would never be committed or deployed.
> Its stylesheet lives in `assets/`.
