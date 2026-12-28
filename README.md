# SuperBot

> **Status:** `reference` — the front page. It points; the pages it names decide.

SuperBot is a Discord bot: moderation, logging, tickets, roles, XP and economy, games (mining,
fishing, blackjack, word chain and more), Bloons TD 6 help, an AI assistant and small community
features. **It is live and actively improved.** See [deployment checks](docs/operations/production-deployment.md)
for the paths that can restart the worker and how to verify the running revision.

## Where to look

| You want | Go to |
|---|---|
| **What is next for the bot**, and what waits on the owner | [`docs/NEXT-TASKS.md`](docs/NEXT-TASKS.md) |
| **What is true right now** | [`docs/current-state.md`](docs/current-state.md) |
| **Test a user journey** | [Acceptance, shared resources and evidence](docs/planning/feature-completion/acceptance.md) |
| **How a feature works** | [`docs/subsystems/`](docs/subsystems/README.md): one page per area. All commands: [`docs/help-command-surface-map.md`](docs/help-command-surface-map.md) |
| Plans, uncommitted ideas or a past decision | [Plan index](docs/planning/README.md) · [Ideas](docs/ideas/README.md) · [Owner records](docs/owner/README.md) |
| Run a service or investigate a failure | [Operations](docs/operations/README.md) · [Bug book](docs/health/bug-book.md) |
| Evidence behind an old claim | [Audits](docs/audits/README.md) · [Archive](docs/archive/README.md) |
| **What the last sessions did** | [`.sessions/`](.sessions/README.md): one file per session, newest date last |
| **Where a file belongs** | [`docs/repo-navigation-map.md`](docs/repo-navigation-map.md) |
| **Another project of the same owner** | [the estate index](https://github.com/menno420/fleet-manager/blob/main/docs/ESTATE.md) in `fleet-manager`: every repository, one line each |

**About to change something?** Start at [`docs/AGENT_ORIENTATION.md`](docs/AGENT_ORIENTATION.md); it
says what to read for which task. People: [`CONTRIBUTING.md`](CONTRIBUTING.md).

## Check a change

Python 3.10, the version CI uses.

```bash
bash scripts/setup_dev_env.sh
python3.10 scripts/check_quality.py --full
python3.10 scripts/check_architecture.py --mode strict
```

Use both for runtime changes. CI can skip heavy checks for Markdown and documentation.
Adding session telemetry currently runs the full suite.
