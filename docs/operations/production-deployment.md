# Production deployment — Railway

> **Status:** `living-ledger` — operational facts about where production runs and how code
> reaches it. Facts verified 2026-06-10 (PR #685); deploy-config + Railway-API access added
> 2026-06-14 (Q-0130). **Agent authority re-scoped 2026-07-02 (owner directive Q-0213):** the
> full-access Railway account token in agent containers is **deliberate** — agents operate the
> Railway control plane directly (service/environment config, variables, deploy-affecting
> settings, creating services), with **read-back verification and a session-log record of every
> change**. The unchanged boundary: **destructive/hard-to-reverse operations — any `*Delete`
> mutation, backup/volume restores, data-loss ops, plan/billing changes — stay ask-first, always.**
> Known-bad setting: do **not** enable Railway's *wait-for-CI* deploy gating on this repo — tried
> before, kept failing under the fast auto-merge cadence (Q-0213 item 5).

Historical token arrangements do not establish access in this session. Check the
available connector, target, scope and current owner limits before acting.

## Where production runs

- **Platform:** [Railway](https://railway.com) — project `superbot-production`, environment
  `production`, **four services** (seen in Railway 2026-12-22):
  - **`worker`** — the bot, built from this GitHub repo (start: `python disbot/bot1.py`).
  - **`Postgres`** — Railway-native Postgres with a `postgres-volume` for data (EU region).
  - **`superbot-panel`** — the control panel (repo `dashboard/`, healthcheck `/healthz`).
  - **`superbot-site`** — the public site (repo `botsite/`). Addresses and settings of both:
    [`botsite-deploy.md`](botsite-deploy.md).
  The inventory of 2026-07-02 (triggers, healthchecks, backups, token capabilities) + the
  new-project Railway plan live in
  [`archive/planning/railway-setup-plan-2026-07-02.md`](../archive/planning/railway-setup-plan-2026-07-02.md).
- **Runtime secrets** (Discord token, `DATABASE_URL`, AI provider keys, …) live in
  Railway **service variables**, not in the repo. For the complete inventory of every
  environment variable the bot reads — where each is read, and whether it is required or
  optional (names + locations only, no values) — see the generated
  [`env-vars.md`](env-vars.md) reference (`scripts/scan_env_usage.py`).

## How code reaches production

**Check each service separately.** A push to main that matches a service's watch
paths can trigger an automatic build. A successful worker replacement restarts
the bot. Plan for interruption before merging runtime changes. A skipped build
leaves the previous release in place. Never restart merely to align SHAs.

1. Check the source, production environment and service in Railway. Compare
   changed paths with the current build settings. On 27 December 2026 the
   worker watched the five paths below, the panel watched `/dashboard/**`
   and the public site watched `/botsite/**`.
2. Match the GitHub commit to the deployment record. Check pending and failed
   attempts as well as the serving revision. Worker #2743 (`80218f59`) succeeded,
   #2745 (`5fd0c5f6`, documentation and telemetry) was skipped and #2744
   (`413a41ba`) subsequently succeeded on all three services.
3. Check startup and readiness, then the effective server setting and an
   authorized interaction. Record each result separately. A database seed,
   feature opt-in or manual verification can remain outstanding after success.
   If a needed change is unwatched, review how to deploy that revision with
   the owner. Rebuilding an older deployment can reuse older code.

- **Builder:** [railpack](https://railpack.com) (v0.27.x at write time). It detects
  Python + pip, creates `/app/.venv`, runs `pip install -r requirements.txt`, and
  starts the `worker` command from the **`Procfile`**: `python disbot/bot1.py`.
- **Slash-command propagation is automatic (#1424).** On boot the bot diff-checks its
  local app-command tree against Discord's live global commands and only calls
  `tree.sync()` when the command *paths* changed — so a deploy that adds/removes/renames
  a slash command propagates on its own, **with no manual `!syncslash`**. (Kill-switch:
  `AUTO_SYNC_COMMANDS=0`.) The manual command stays the backstop: `!syncslash global`
  previews the live-vs-local diff and syncs only if it changed, and `!syncslash global
  force` resyncs unconditionally for parameter/description-only edits the conservative
  path-diff deliberately misses (`!syncslash guild` is still the instant per-guild dev
  refresh). So slash propagation is **not** a maintainer post-deploy step.

## Python version — pinned, and why

- **The pin: `.python-version` (repo root) = `3.13.13`.** Railpack reads
  mise-compatible version files and installs that exact interpreter from
  precompiled [python-build-standalone](https://github.com/astral-sh/python-build-standalone)
  (pbs) binaries.
- **Why pinned:** with no pin, railpack floats on its default (`3.13` → *latest*
  patch). On 2026-06-10 that resolved to CPython **3.13.14**, released upstream
  *after* pbs's latest binary release (`20260602`) — no precompiled binary for
  `x86_64-unknown-linux-gnu` existed, and every build failed at `mise install`
  (`mise ERROR … no precompiled python found`). A known Railway failure class (the
  same race hit other users on 3.13.11). A floating version re-runs this race on
  every CPython patch release; a pinned one never does.
- **Precedence:** a `RAILPACK_PYTHON_VERSION` service variable would override the
  file — keep it **unset** so the repo stays the single source of truth.
- **Bump procedure** (deliberate, never automatic):
  1. Pick the target patch and verify a pbs binary exists for Railway's platform:
     ```
     curl -s -o /dev/null -w "%{http_code}" -I -L \
       "https://github.com/astral-sh/python-build-standalone/releases/download/<TAG>/cpython-<VER>+<TAG>-x86_64-unknown-linux-gnu-install_only.tar.gz"
     ```
     (`<TAG>` from [latest-release.json](https://raw.githubusercontent.com/astral-sh/python-build-standalone/latest-release/latest-release.json);
     expect `200`.)
  2. A `.python-version` change alone falls outside the verified watch paths. Plan an approved
     build of the new revision and inspect its Railway build log. The Packages
     table must read `python │ <VER> │ .python-version` (not `railpack default`).
- **Known drift (open question Q-0085):** CI and local tooling run **Python 3.10**
  (pinned in the workflows and every `python3.10 -m` rule); production runs
  **3.13** and always has (the unpinned default predates this doc). Alignment
  direction is an owner decision —
  [`owner/maintainer-question-router.md`](../owner/maintainer-question-router.md) §36.

## Deploy configuration (Railway service settings)

Baseline from 2026-06-14. Rechecked the production worker start command and watch
paths on 2026-12-27. Recheck other settings before relying on them.

| Setting | Value | Note |
|---|---|---|
| Custom Start Command | `python disbot/bot1.py` | Set in the service UI; matches the `Procfile`. |
| Custom Build Command | (none) | railpack autodetects Python + pip. |
| Watch Paths | `disbot/**`, `requirements.txt`, `requirements-dev.txt`, `pyproject.toml`, `Procfile` | Recheck `build.watchPatterns` when diagnosing a skip. |
| Healthcheck Path | (none) | No Railway path reported. Application probes exist separately. |
| Cron Schedule | (none) | Long-running process, not a scheduled job. |
| Teardown | off | The old deployment is not force-stopped the instant a new one starts. |
| Serverless | off | The bot must stay resident (persistent Discord gateway); never scale-to-zero. |
| Skipped Builds | off | Historical setting. Watch filters can still skip a build. |
| Railway config file | (none) | Config lives in the dashboard + repo `Procfile` / `.python-version`. |

Keep the gateway resident. Review lifecycle effects before changing Railway health
checks. [The private HTTP server](../../disbot/healthserver.py) distinguishes
`/health` (event loop) from `/ready` (Discord login and command admission).
Do not expose it publicly for a test.

## Which Railway token? (account vs project)

Railway has **two** kinds of API token, on two different pages — this is the part that
trips people up. Both work with the tools here; pick by how much scope you want.

| | **Project token** (preferred) | **Account / workspace token** |
|---|---|---|
| Where | **Project → Settings → Tokens** (set environment `production`) | Account **Settings → Tokens** |
| Scope | just this one project + environment (least-privilege) | your whole account / workspace |
| Env var to set | **`RAILWAY_TOKEN`** (the var Railway's own hint names) | `RAILWAY_API_TOKEN` |
| GraphQL header | `Project-Access-Token` (the tools set this for you) | `Authorization: Bearer` |
| Verify with | `railway_vars.py list` (a project token has no `--whoami` identity) | `railway_logs.py --whoami` |

**Recommendation:** create a **project token** (e.g. named `claude`, environment
`production`) and set it as **`RAILWAY_TOKEN`** in the agent's environment. Only reach for
an account token if a project token returns "Not Authorized". (`RAILWAY_PROJECT_TOKEN` is
accepted as an alias for `RAILWAY_TOKEN`.) The **ids** are still required either way — the
token says *who you are*, the ids say *which resource*.

## Hermes read-only log access (Railway API)

**Posture (Q-0130, 2026-06-14):** the "no Railway access" rule now has one
**read-only** exception — Hermes (and any agent) can read the bot's production logs
through the Railway public GraphQL API. This unblocks the `superbot-log-triage`
skill. It is **read-only by construction**: the reader issues GraphQL *queries*
only, never a mutation — no deploy / restart / scale / delete. Operate/write access
stays the maintainer's (the broader-access ladder is the open half of Q-0130).

**Reader:** [`scripts/hermes/railway_logs.py`](../../scripts/hermes/railway_logs.py)
(stdlib-only). It resolves the bot service's latest deployment and prints its logs.

```
python3.10 scripts/hermes/railway_logs.py -n 400     # latest deployment's logs
python3.10 scripts/hermes/railway_logs.py --whoami   # verify the token works
python3.10 scripts/hermes/railway_logs.py --json     # raw JSON for tooling
```

**One-time maintainer setup:**

1. Create a **read-only token** at <https://railway.com/account/tokens>. A **project
   token** scoped to the verified `superbot-production` project is least-privilege and
   preferred; an account/workspace token also works (broader scope).
2. Find the ids in the dashboard URL
   `railway.com/project/<PROJECT_ID>/service/<SERVICE_ID>` (the `worker` service).
   The production environment id is optional.
3. Put them in **Hermes's environment** (the VPS — never the repo):
   - **`RAILWAY_TOKEN`** (project token) **or** `RAILWAY_API_TOKEN` (account token) —
     see *Which Railway token?* above
   - `RAILWAY_PROJECT_ID`, `RAILWAY_SERVICE_ID`, optional `RAILWAY_ENVIRONMENT_ID`
4. Verify: `railway_vars.py list` (project token) or `railway_logs.py --whoami` (account
   token), then `python3.10 scripts/hermes/railway_logs.py -n 50`.

**Auth detail:** account/workspace tokens use `Authorization: Bearer <token>`;
project tokens use `Project-Access-Token: <token>` — the script picks the header from
whichever env var is set (project token preferred when both are present). Endpoint:
`https://backboard.railway.com/graphql/v2`.

**Network:** running it from a cloud routine/sandbox needs that environment's network
policy to allow `backboard.railway.com`; on Hermes's VPS normal outbound is enough.

## Env variable read/write (Railway API)

**Posture (Q-0130, 2026-06-14 — owner-authorised _write_).** Beyond read-only logs,
the owner explicitly granted agents **read _and write_ access to the bot's service
environment variables** (the Discord token, `DATABASE_URL`, AI keys, …) via the Railway
API — to verify them at a glance and change them quickly, accepting the risk. This is a
genuine write capability. It is **separate from** deploy / restart / scale / rollback,
which remain the maintainer's.

**Tool:** [`scripts/hermes/railway_vars.py`](../../scripts/hermes/railway_vars.py)
(reuses the logs reader's transport).

```
python3.10 scripts/hermes/railway_vars.py list             # names, values masked
python3.10 scripts/hermes/railway_vars.py list --reveal     # names + values (SECRETS!)
python3.10 scripts/hermes/railway_vars.py get DATABASE_URL  # one value, to verify it
python3.10 scripts/hermes/railway_vars.py set NAME VALUE     # create/update (redeploys)
echo -n "secret" | python3.10 scripts/hermes/railway_vars.py set NAME   # value via stdin
python3.10 scripts/hermes/railway_vars.py set NAME VALUE --no-deploy   # stage only
python3.10 scripts/hermes/railway_vars.py unset OLD_NAME    # delete
```

**Guardrails baked in:** `list` / `get` never mutate; `list` masks values unless
`--reveal`; `set` / `unset` print an audit line to stderr and never echo the token;
`set` reads the value from stdin when omitted so secrets stay out of `argv`.

> **A `set` / `unset` triggers a Railway redeploy by default** — that is how the change
> takes effect. Pass `--no-deploy` to stage a value without redeploying. So an env-var
> edit *is* effectively a deploy unless you stage it; keep that in mind, since deploys
> otherwise stay the maintainer's.

**Setup (one-time, maintainer):** needs a **write-capable** token (a project token set as
**`RAILWAY_TOKEN`** — see *Which Railway token?* above — or an account token as
`RAILWAY_API_TOKEN`) **and all three ids** — variables are per-environment, so
`RAILWAY_ENVIRONMENT_ID` (production) is required alongside `RAILWAY_PROJECT_ID` and
`RAILWAY_SERVICE_ID`. Put them in the agent's environment (the Claude Code cloud
environment's variables and/or Hermes's VPS), and allow `backboard.railway.com` in that
environment's network policy.

## Backups

Since 2026-12-22 the only backup runs in the **private** repo `menno420/estate-backups`, workflow
`superbot-backup.yml`, every Sunday 03:17 UTC and on demand. How it works and how to restore:
`superbot/README.md` in that repo.

- It leaves out everything that is free to find online (all Bloons game data, cached video data): about
  1 MB instead of 375 MB. A run over 50 MB is refused.
- Every run restores the copy and compares every table before storing it.
- A new table with bulk data that can be fetched again belongs in the `SKIP` list of `superbot/backup.sh`.
- After a database password change, the secret `SUPERBOT_DB_URL` in that repo has to be set again.
- The old job here (`backup-db.yml`) put the whole database, member data included, in artifacts any
  signed-in GitHub user could download. Do not bring it back: **this repo is public**.

Railway's own volume backups are not available on the Hobby plan (checked 2026-07-02).

### Ad-hoc / local backup

```
DATABASE_PUBLIC_URL=<url> python3.10 scripts/backup_db.py [--output-dir /path]
```

Requires `pg_dump` on PATH (`brew install libpq` on macOS;
`apt-get install postgresql-client` on Debian/Ubuntu).

### Railway-native snapshots (complement, not replacement)

Railway's Pro plan includes **Point-In-Time Recovery** and database snapshots in the
Postgres service UI.  Enable them if available on the current plan — they recover
from in-cluster data corruption, while the offsite `pg_dump` above survives a full
Railway service loss.  The two are complementary.

## Incident log

- **2026-06-10 — worker build outage (~21:00–21:45 UTC).** Three consecutive build
  failures (the #681 and #680 merge deploys + a manual retry): railpack default
  resolved to binary-less CPython 3.13.14 (see "Why pinned" above).
  **Impact (owner-corrected 2026-06-11): no user-facing downtime** — Railway
  keeps the active deployment serving until a new build goes live, so the
  previous instance ran throughout; Postgres Online throughout. The real
  impact was a **silent ship-blocker**: no new code could reach production
  until the pin landed. Fix: the `.python-version` pin, PR #685, merged the
  same hour. Diagnosis artifacts: the maintainer's uploaded build log; pbs
  asset probes (3.13.13 → 200, 3.13.14 → 404).
