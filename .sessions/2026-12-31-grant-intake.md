# 2026-12-31 — grant-intake

> **Status:** `complete`
> **📊 Model:** gpt-6

## Context delta

- **Needed but not pointed to:** #2949's unknown-evidence test reused an event for a different action.
- **Pointed to but didn’t need:** Live access or migrations.
- **Discovered by hand:** Validation and history quarantine returned before the refusal transaction. A corrected payload could reuse the original event.
- **Decisions made alone:** Retain only the refusal key and count for a verified enrollment. Leave mixed or unknown scopes untouched. Preserve missing history when an open event or operation still witnesses it.
- **Flagged for maintainer:** Real producers must authenticate scope, bind IDs once, handle missing identity and keep erasure evidence outside a restore. No production writer changed.
- **🛠 Friction → guard:** Exercise poisoned retries, lost evidence, concurrent intake and replay after repair in the disposable PostgreSQL suite.

## 📤 Run report

#2953 is stacked on the reviewed integration head. Check the exact branch in Actions after targeting main. A conflict check alone cannot verify PostgreSQL. Independent review, telemetry and any further integration belong to the coordinator. Q-0293 remains partial.
