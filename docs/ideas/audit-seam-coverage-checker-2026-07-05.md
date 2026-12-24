# Idea — an "audit-seam coverage" checker (catch unaudited mutations at authoring time)

> **Status:** `reference` — ✅ **BUILT advisory 2026-07-06** as `scripts/check_audit_seam.py` (wired
> `continue-on-error` in `code-quality.yml`; `architecture_rules/audit_seam_exceptions.yml` allowlist;
> 19 unit tests). Captured 2026-07-05 (Q-0089) from the "save fixes" session (PR #1728). This doc is the
> spec + calibration; the shipped module's docstring is the current reference. **Promotion to a hard
> gate is owner-gated (Q-0239 G4)** after a clean band.
> **Subsystem:** none (cross-cutting, `scripts/` tooling)
>
> **Build note (2026-07-06):** naive per-function reachability was still too noisy; two refinements made
> it credible — (1) **import-qualified** db-call detection (`db.set_x` via a `utils.db` alias, not a bare
> name → the `self.add_item`/`inventory` collision is a non-issue), and (2) **auditable-domain scoping**
> via *direct* write+emit co-occurrence (a db write only fires when its domain is audited *somewhere*,
> which is collision-proof — the name-merged graph would otherwise mark whole game domains auditable off
> a generic verb like `credit`/`award`). The db-write dimension now fires **only** on bug #6 (unaudited
> write to an audited domain), never on economy/games/session writes. Baseline: 6 findings, all triaged
> legit + allowlisted with reasons. Full write-up: `docs/archive/planning/ci-followups-handoff-2026-07-05.md` §5.

## The pattern this would catch

Four of the eight Stage-2 "save fixes" (#1728) were the **same defect class**: a code path that
performs a real mutation *without ever reaching the audited seam* (`emit_audit_action`):

- **bug #3** — admin cog load/unload/reload + restart + log-level: runtime mutations, zero audit.
- **bug #5** — security raid-lockdown slowmode: a direct `channel.edit()` that bypassed
  `ChannelLifecycleService` (and thus its audit companion).
- **bug #6** — the word/strict toggles wrote `utils.db` directly (no audit) and `!cleanuphistory`
  called `apply_history_cleanup_plan` directly while moderation routed the *same* function through
  the audited `_record_action`.

Each was invisible until a human walked the subsystem. The existing
`test_no_direct_channel_mutations` invariant catches *one* narrow slice (channel mutations in
`channel_cog` + `views/channels`) — this session widened it to `security_service` (the
friction→guard for bug #5), but that is a whack-a-mole, file-by-file allowlist.

## The idea

A general **audit-coverage checker** (AST-based, on the repo's own graph — same family as
`check_architecture.py`) that flags any function which performs a **state mutation** whose success
path does **not** reach `emit_audit_action` (directly or through a known audited seam):

- **Mutation signals:** a call to `<x>.edit()/.delete()/.set_permissions()/.clone()` on a
  Discord object; a `pool.execute`/`INSERT`/`UPDATE`/`DELETE` outside `utils/db/`; a call into a
  known mutation-table write helper (e.g. `db.add_prohibited_word`, `db.set_wordfilter_strict`).
- **Audited-seam signals:** the function (or a callee it delegates to) reaches
  `emit_audit_action`, or routes through a registered `*_mutation` / lifecycle service that does.
- **Verdict:** a mutation with no reachable audit → a finding, unless allow-listed in
  `architecture_rules/` with a reason (the same bypass mechanism `check_architecture` uses).

This turns "did we remember to audit this?" from a subsystem-walk discovery into a CI signal —
it would have caught bugs #3/#5/#6 at authoring time.

## Why it's disposable / graduated (Q-0105)

Start it **advisory** (warn-only, unverified): the reachability analysis for "does this eventually
audit?" is exactly the kind of heuristic that false-positives (the CodeGraph `dead-unresolved`
lesson). Run it a few sessions, confirm its findings against ground truth, and only then promote it
to a hard gate. If it proves noisy across multiple sessions, delete it — the subsystem walk is the
backstop.

## Prior art in-repo

- `scripts/check_architecture.py` + `architecture_rules/` (the AST + allowlist pattern to reuse).
- `tests/unit/invariants/test_no_direct_channel_mutations.py` (the narrow, per-file version this
  generalizes).
- The mutation-seam rule in `.claude/CLAUDE.md` and `docs/ownership.md` (the contract it enforces).

## Verified against the fresh-rebuild plan (2026-07-05) — this is NOT redundant with the rebuild

Two independent agents cross-checked the rebuild design docs (the seam-consistency matrix §3/§6, the
workflow-engine spec `07`, the compiler-fence spec `01`, the data-integrity spec `11`, the checker
backlog). Findings, cited so a later session can trust them:

- **The rebuild handles this class much better than the current bot — but structurally, not by this
  checker.** In the rebuild, audit is emitted by the **K7 workflow engine** as an intrinsic step of
  running any mutation (you never hand-call `emit_audit_action`), and the `audit_completeness`
  compile fence (`sb/kernel/workflow/compile.py`; spec `01` P6) makes a *declared*-mutating unit that
  isn't a `WorkflowRef` a `SEMANTIC_VIOLATION` → **CI-red / `FAILED_STARTUP`** (the bot won't boot).
  Delivery is durable via the transactional event-outbox (`enqueue_audit_action`, `AT_LEAST_ONCE` —
  "loss structurally impossible"), which also closes the current bot's best-effort-emit gap.
- **But the fence is explicitly "never an AST" — it trusts the developer-declared `effect` field.**
  So it cannot catch the two cases that ARE this bug class: (1) a leaf handler that **mis-declares**
  `effect="read"` but writes through the still-legal `db.transaction()` port (only *raw asyncpg* is
  fenced), and (2) a raw Discord **state** mutation (`channel.edit` / `member.ban` / `add_roles`)
  inside such a handler — there is a named AST egress fence for `channel.send`, but **none for
  Discord state mutations**, and even the send-egress fence (RC-21 / Q-D26) is still `PENDING`, not
  frozen. The rebuild's own data-integrity spec `11` concedes it: *"none [of the oracles] reads a
  live row against a rule,"* and names an "unaudited `set_coins` mint" as corruption "never
  re-examined by anything, ever."
- **This checker is the missing AST complement to `audit_completeness`:** the fence *trusts* the
  `effect` declaration; this checker would *verify* it (body-scan: a function that actually writes
  DB/Discord state whose success path never reaches the audited seam, AND its declared `effect`
  must match). It is **not** in the rebuild's checker backlog
  ([`rebuild-critical-review-checkers-2026-07-03.md`](./rebuild-critical-review-checkers-2026-07-03.md))
  or the review rubric — the design *deliberately* chose the manifest proxy over an AST check.

**Two homes, therefore:** (1) build it in the **current bot** now (maps directly onto
`check_architecture.py` + `architecture_rules/`); (2) add it to the **rebuild's checker backlog** as
the AST verifier of `audit_completeness`'s declared `effect` + a Discord-state-mutation egress fence.
Cross-referenced from that backlog idea's §"Audit-coverage AST checker".

## Calibration (2026-07-05, CI-setup redesign PR #1737 — for the session that builds this)

Before writing the checker, this session measured two candidate scopings against source so the build
starts calibrated (Q-0105 "confirm against ground truth"):

- **A module-level `*_mutation.py` heuristic is too broad AND misses the bug class.** Of the 12
  `disbot/services/*_mutation.py` modules, **5 have no `emit_audit_action` reference at all**
  (`ai_instruction_mutation`, `ai_orchestration_mutation`, `ai_policy_mutation`, `btd6_source_mutation`,
  `btd6_strategy_mutation`) — several legitimately (AI-config / BTD6-data writes that aren't
  user-facing auditable actions), so "module lacks audit" is a ~42% false-positive signal. Worse, the
  **actual #1728 bugs lived *outside* `*_mutation.py` entirely** (admin-cog runtime mutations, a
  `security_service` direct `channel.edit`, `!cleanuphistory` calling the plan fn directly) — a code
  path that *never reaches the mutation seam* is invisible to a per-module scope.
- **Therefore the checker must be per-*function* reachability, repo-wide** (cogs/views/services, not
  just `*_mutation.py`): a function whose success path performs a write signal
  (`utils.db.*` write helper, `pool/conn.execute`, or a Discord state mutation
  `.edit/.delete/.set_permissions/.ban/.kick/.add_roles/.remove_roles`) but never reaches
  `emit_audit_action` — directly or through a registered `*_mutation`/lifecycle seam — is the finding.
  This is genuinely FP-prone (reachability through indirection) → **build it warn-only with an
  `architecture_rules/` allowlist, validate over several sessions before any G promotion.** Not shipped
  in #1737 (a naive stub would be noise); shipped instead: the ground-truth measurement above + the
  precise spec in [`../archive/planning/ci-setup-redesign-2026-07-05.md`](../archive/planning/ci-setup-redesign-2026-07-05.md)
  §C.5.
