# scripts — commands you run by hand or that CI runs

**Belongs here:** a command for working on the repository.
**Not here:** anything the bot itself imports (`disbot/`), or a simulation or prototype (`tools/`).

The first line of each file says what it does. Most follow their name:

| Name starts with | What it does |
|---|---|
| `check_` | Checks one thing and exits non-zero when it fails; some only warn. **`check_quality.py --full` runs what CI runs.** |
| `scan_`, `export_`, `*_scoreboard`, `*_map` | Reads the source and prints or writes a list |
| `claude_` | Runs as a Claude Code hook |
| `btd6_`, `fetch_`, `parse_`, `import_`, `seed_`, `upload_` | Bloons TD 6 data |
| `backup_db.py`, `ai_review_triage.py` | Work on the bot's own data |

`hermes/` belongs to the Hermes server
([`docs/operations/hermes-control-plane.md`](../docs/operations/hermes-control-plane.md)). `lib/` is shared code for the scripts.
