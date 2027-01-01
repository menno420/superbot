# Independent grants for one Discord role

> **Status:** `reference` · [Q-0293](../owner/maintainer-question-router.md#q-0293--preserve-independent-role-grants-2026-12-30) · [role acceptance](feature-completion/units/role.md)
>
> Independent ownership remains dormant. For the held legacy worker,
> [QA43](#qa43-held-worker-and-recovery) supersedes QA39 expiry guidance.

## Invariants before changing writers

- A target is a server, member, exact join instant and role ID. No name-based
  matching. Refuse missing join evidence. Re-resolve the membership and role
  before every Discord mutation. Never apply old work against a new join.
- One active source is a kind and a stable identifier within that target.
  Recording a second independent source can require zero Discord writes.
  Remove only the specified source. Only losing the last one removes access.
  A timer-only holder may deliberately end that timer. A missing reaction
  or a repeated callback is never permission to cancel another source.
- XP corrections and rule deletions leave earned grants alone. Recalculation
  explicitly authorized by an admin can withdraw an earned source. Tier
  promotion only retires the old tier of the same chain after confirming
  the new grant. No silent loss of other earned or permanent access.
- Preflight every affected target before starting an exclusive switch. If
  any outgoing role would remain, refuse the entire switch. Explain privately
  that another source keeps the role and suggest contacting a moderator.
- Explicit moderator revocation clears sources and blocks future automated
  restoration even when the member already lost the role. Only a deliberate
  fresh staff grant clears that fence. The caller must authorize both actions.
- A Discord role with no receipt has unknown origin. An absent role with
  receipts may have been manually removed. Neither state permits guessing.
  Block divergence for staff review. Never adopt history on read. A moderator
  may still explicitly revoke. External observations alone never become grants.
- Reject stale revisions, changed identity and unfinished operations. A refusal
  authorizes **no** grant or Discord change. Retain the intake key. A successful decision proposes
  a source set and a Discord delta. Persistence owns the revision increment,
  authorization, expiry and recovery. No mutation on duplicate unchanged input.

## Conversion map · 31 December · PARTIAL

The [writer check](../../tests/unit/invariants/test_role_writer_inventory.py)
pins ten direct method references in four services, including both compensation
directions. It also flags literal role replacement in edit calls. Dynamic
dispatch, expanded keyword dictionaries and raw HTTP require manual review.
Shrink the list as each path moves behind role_grants_service. Keep all
conversions disabled until one coordinated cutover.

Every row below requires the same evidence. At first intake persist the
producer event ID, original enrollment UUID, exact UTC join, guild, member,
role IDs, authority and source configuration revision. Reject replaced
roles, retired inputs, changed permissions or fresh joins. Capture interaction
IDs once. Scheduled work needs stable occurrence IDs. A gateway observation
without durable identity can prompt a fresh comparison only. Recheck all
conditions immediately before mutation. The source key survives retries
and renames. A new qualifying event has its own intake ID.

**Turn** means process-local member serialization. Legacy database calls
and Discord actions commit separately. For every path reserve under a
member lock then sorted target locks. Commit before Discord. No second
dispatch after uncertain delivery. Re-read the same receipt and fresh
membership, quarantine partial changes, and show staff the exact IDs
privately. Never compensate an externally changed role. A staff decision
must carry fresh authority and a separate recorded request.

| Current path and boundary | Proposed key and authority | Compatibility and acceptance |
|---|---|---|
| reaction_role_service._select → _apply_in_turn, buttons and dropdowns, turn | Menu ID within role target. Verify current linked post, revision, eligibility and actor. | Read selections by source. Add the same role from two menus and release either. The other survives. |
| Exclusive selection and rollback in _apply_in_turn, turn around separate calls | Same menu ID. Validate the entire outgoing set and new role before dispatch. | Block an earned exit. Interrupt after the first call and verify no blind undo, even after restart. |
| _reaction → _apply_in_turn, turn | Binding generation, message ID and normalized emoji. Verify fresh reaction presence and current binding. QA43 reads both reaction types in rehearsal only. | Coalesce duplicate events. Deliver a delayed removal after rebind and verify no other grant changes. |
| role_grants_service._grant, _expire, retire_timer and _supersede, turn plus migration 080 writes | Stable timer ID with deadline revision. Check staff delegation, trusted sweep cutoff or explicit early exit by holder. | Keep timer when another source arrives. Race renewal with expiry and reject old callbacks after rejoin. Retire legacy supersession at cutover. |
| role_automation.compute_assignments → _apply_single, turn per assignment. XP listener, xp_role_sync, xp_migration, setup operations and diagnostics feed this path. | Immutable threshold ID and chain for XP or tenure. Verify qualification and current rule version. | Record already-held access. Grant the higher tier first. Preserve other chains, namesakes and unrelated grants through failure. |
| Administrative XP changes and threshold deletion, score/config writes separate from role application | Preserve original earned source. Only an authorized explicit recalculation releases it. | Reduce XP, import, clear the rule and check retention. Test recalculation separately. |
| welcome_service and adventurer_start._give_role plus existing-player bulk apply, via role_automation turn | Entry rule ID or adventure entitlement ID. Verify active configuration and current eligibility. | Duplicate join or setup retries converge. Re-evaluate returning players without copying old grants or changing saves. |
| automation_executor._apply_rule_role, both directions in the member turn | Stable rule and action IDs. Require authorized rule, current scope and hierarchy. Bind release to the originating grant. | Recheck the original scheduled instant, exact join, rule revision and active guild after waiting. Test disabling the rule during execution. A removal cannot clear a manual grant. |
| role_cog and management callers via role_automation.apply, per-member turn. External moderator edits have no shared lock. | Staff grant ID. Recheck Manage Roles, hierarchy and exact member. Use a distinct authorized revoke or restore. | Revoke even if absent. Block automation until explicit restoration. An unexplained external delta requires staff review. |
| role_lifecycle_service deletion and menu unlink, separate configuration cleanup | Retire exact role or binding ID with deletion authority. | Preserve outstanding evidence. Same-name recreation never inherits grants. Review orphaned sources before removing them. |

## Disposable membership checks

The PostgreSQL fixture locks an enrolled membership under READ COMMITTED
before reserving a sorted set of role IDs. Other isolation modes fail closed.
Retries must match the full set and each original intent. Mixed no-op batches
roll back. A pending action blocks new work even on another role. A confirmed
step plus an aborted step requires review in either completion order. This
prototype has no staff resolution UI. Retain the targets and receipts until
resolution. Member erasure cascades through requests, targets and sources.
Production still needs an authorized reconciliation path and durable evidence
when a target disappears. Never use a new request ID to bypass a refusal.

## Storage and cutover gates

Migration 080 stores a renewable expiry per server, member and role. It has
neither independent source keys nor a join identity. Keep it intact. Reserve
a new number after checking all branches. Add a target table keyed by those
three IDs plus joined_at (UTC timestamptz), with revision, revoked flag and
a pending operation reference. Add source rows keyed by the target foreign
key, kind and stable key. Use a composite foreign key and cascade erasure.
Enforce positive IDs, a bounded nonempty source key and a known kind. Use
an operation record per member change with a unique request ID, revision,
before and intended source sets and per-role observed outcomes. Include
these records in member export, guild removal and member erasure. Discard
completed operation details once deduplication and recovery allow. Keep
source keys free of names and chat content.

Extend utils/db/role_grants.py and services/role_grants_service.py. Under
utils.member_turns.one_at_a_time, read fresh Discord state and recheck actor,
hierarchy, rule revision and membership. In a short transaction, lock all
targets in role ID order including absent targets via insert on conflict,
check revisions and reserve one operation. Commit before Discord I/O.
Never hold PostgreSQL locks across HTTP. A second worker seeing pending
work must reconcile first. Recheck membership, role, permissions and the
reservation before dispatch. Compare-and-set completion, including source
edits with no Discord call. Never mutate the timer outside this protocol.

Lost acknowledgment, cancellation or restart leaves a reservation. Fetch
current membership, role and receipts. Verify the same operation before
finalizing. A delayed gateway event only prompts a fresh read. Recheck
reaction presence for reordered callbacks. If the result could reflect
an intervening moderator change, quarantine for explicit review. Never
blindly undo or replay. Discord provides no atomic join or revision guard
across the HTTP boundary. Re-read after the call and report ambiguity.
Skip work for departed members and deleted roles, invalidate old pending
work and never replay it for a namesake.

Before enabling writes, prove new and upgraded schemas on disposable
PostgreSQL with old timers, two independent connections, renewal during
expiry, blocked swaps, duplicate requests, lost commit acknowledgments,
crash before and after each HTTP call, rejoin, deletion and erasure.
No automatic backfill. Resolve outstanding legacy timers and unknown
origins with explicit review before cutover. Drain old writers, confirm
all entry points use the service and keep one active worker. Require owner
approval for migration and rollout. Before activation the old worker ignores
the new tables. After activation stop writers, preserve pending records,
reconcile and roll forward. Old sweepers cannot safely consume new state.

## Disposable evidence and release sequence (30 December, #2921)

The [receipt suite](../../tests/unit/db/test_grant_receipts_database.py)
now plans under the target lock. Two menus can contribute in either order.
An ordinary release cannot retract XP or tenure. Only a separate, authorized
recalculation may do that. One request can require different Discord changes
for different roles. Read its outcome by exact target and request together.
The fixture takes an explicit held observation. It neither authorizes callers
nor performs HTTP. The [timer extension](https://github.com/menno420/superbot/pull/2924)
stores the absolute expiry on the source. Its operation deadline means
the requested new expiry for an add and the exact stored deadline for
an expiry. The synthetic clock defaults to the fixture join, so the sweep
must supply its own observation at or after the captured deadline. The service must validate UTC
instants and caller intent. A pending removal prevents renewal. If removal
wins, require a new authorized request with fresh membership evidence.
Never resubmit a blocked renewal automatically. A member can still
deliberately release the timer before its deadline.

The fixture uses the target revision to invalidate stale writers. The
live migration 080 table has no such reservation. A second worker may
renew the same row during Discord removal. A conditional delete alone
cannot undo the external removal. Keep one worker and avoid overlapping
legacy sweeps until every writer uses the same protocol. Do not copy
these test tables into startup migrations.

1. Preserve the tested member lock, request identity, immutable target lists
   and mixed-result quarantine. Add per-timer generations for conversion.
   Retain target tombstones. Cascading a deleted role's operations can hide
   mixed results from the fixture's guard. Verify manifest completeness
   before accepting new work. Test process death with both delivery orders
   and reread after lost commit replies. Unknown delivery must remain pending
   or under review, never a new dispatch.
2. On disposable databases, test fresh installation and upgrade from the
   latest schema with legacy timers. Compare every old timer and deadline
   before and after. Exercise export and erasure, concurrent renewal during
   expiry, departure, role deletion and a new role with the same name.
   Rehearse restore from a snapshot. Fail the release on any unexplained
   difference, duplicate write or replay across a new join.
3. Seek separate approval for the additive schema and any ownership conversion.
   Inventory old writers and unresolved timers. Keep all new writers disabled.
   Verify constraints, indexes, zero adopted sources and unchanged legacy rows
   before continuing. If verification fails, stop here and leave additive
   objects unused. Removal requires a separately reviewed migration.
4. Before activation, verify a compatible worker, drain old jobs and confirm
   no active games or pending role operations. Disable old writes and sweeps
   for the pilot scope together. Confirm no second worker can bypass the
   reservation. Pilot only on approved disposable targets. Check per-source
   counts, oldest pending age, ambiguous outcomes and duplicate dispatches
   without logging member details. Require explicit reconciliation of legacy
   state before wider rollout.
5. On divergence, stop new dispatch and sweeps. Preserve operation IDs,
   source sets, versions and timestamps. Compare fresh membership and exact
   role IDs with the preimage and intended result. Finalize only proven
   outcomes by revision. Escalate ambiguous or intervening staff edits.
   Roll forward with a compatible reader and repeat the pilot before resuming.
   Never restore an old snapshot over newer Discord changes.

## Recovery rehearsal and remaining boundaries (30 December)

[Upgrade and restore](../../tests/unit/db/test_grant_upgrade.py) uses
two disposable PostgreSQL servers. The fresh path and migration 080
upgrade both passed. The upgraded path includes an overdue timer, a
deadline spanning a join, an orphan and a renewal in another guild.
After a forced transactional failure the legacy rows and sequence were
unchanged. A custom-format dump restored on the second server preserved
the rows, sequence, constraints and indexes. Reopening with the legacy
reader and inserting a new timer succeeded. No historical ownership
was inferred. This covers recovery **before** activating new writers.

In the disposable [receipt suite](https://github.com/menno420/superbot/pull/2933), deleting either or both targets from
a partially successful request allowed a new reservation. The membership
check now compares requests and recorded role IDs in both directions
before accepting work. Retire a deleted role by exact ID and preserve
the outcome. Pending retirement needs review. Erasing one membership
removes its dependent rows without erasing a matching request elsewhere.
Those original checks could not detect a lost request together with all of its
receipts. Before production use, bound the history scan, add an authorized
review path, exercise exports, and verify recovery with live sources
in a disposable database.

Four writers need a coordinated switch. Menu and reaction paths must
preserve source identity. Timer expiry needs a membership generation.
Role automation must carry the originating XP, tenure, welcome or
adventure grant. The automation executor must join the same member
turn. An observed Discord change alone cannot distinguish a staff
decision from a delayed event. Do not retry an uncertain grant or
reverse an unattempted change.

## QA34 follow-up · Disposable only (#2941)

The member row now carries a random enrollment ID and a request count.
Capture the ID at intake even if the exact join is known. A stale completion,
retirement, erasure or export must never refresh it from the current row.
The count catches deletion of a manifest together with every operation.
It cannot detect a coordinated replacement or loss of the witness itself.
A generated bit-set model checked 360,000 single-target transitions across
nine source types. It provides no evidence of live writer adoption.

Before activation, keep the full comparison for offline audits. Measure a
bounded protocol with sealed, immutable request ranges and a per-member
watermark. Validate the open range under lock, quarantine a gap or overflow
and retain replay protection for sealed requests. A plain LIMIT can hide
a mixed outcome. Test compaction, erasure and restore together before
retiring history. The private projection includes string IDs, source kinds,
dates and outcomes. Only an authenticated self-service context may supply
the guild and recipient. Serialize handoff with erasure, cancel queued work
on erasure and revalidate at delivery. The test stops at a transaction-local
handoff. Never hold the transaction across Discord HTTP.

For a saved draft, bind the original location (including no post), actor,
destination and full preview to the request. Consume the dispatch permit
once. Read the receipt after a lost commit response. The earlier fixture used xmin. The disposable revision now advances on
parent and choice writes, including undo in the same transaction. Lock the parent before options everywhere,
including standalone replacement, deletion and cosmetic refresh.

For a new draft, persist a shared draft ID before role creation. Reserve
the draft generation and each choice before calling Discord. Store returned
role IDs before proceeding. A missing response leaves that choice pending.
Never adopt a namesake. Recheck the actor, role IDs, hierarchy, Manage Roles
and destination View Channel, Send Messages and Embed Links before sending.
Check the affected row before removing an old post. If delivery is unknown,
tell staff “Your draft is saved. I couldn't confirm the post. Check the
destination and original message before trying again.” Keep retries blocked
until an authorized operator verifies the exact result. These are release
gates. The fixture cannot verify Discord permissions or accepted messages.

## Disposable recovery contract · 31 December

GrantRequest and Intent in the existing policy validate one immutable
manifest of up to 25 roles. The PostgreSQL experiment consumes that same
contract. Only a fresh reservation permits dispatch. Unknown observations
or outcomes cannot act as booleans. A cancellation between statements
rolls back that phase. A lost commit reply still requires exact readback.

The open window holds up to 32 requests. Compare ordered event IDs,
ordinals, per-role operation evidence and live sources before admitting
work. Seal only terminal, consistent windows. Keep an indexed tombstone
for each accepted event until membership erasure. The 10,000-row rehearsal
checks the open-range index and an offline continuity audit. Tombstones
grow with accepted events. The live source comparison still scales with
current targets and grants. For a valid enrollment, blocked, busy and
unchanged plans roll back their mutations but leave an immutable event
key without a grant ordinal. A new action needs fresh evidence. Invalid
inputs and quarantine still require a producer-side fence. Real producer intake, retention policy and source retirement
remain release gates.

A restored database can be internally consistent and still predate an
erasure. Keep writes and exports disabled until independently held erasure
and generation evidence is reconciled, then audit history offline. Missing
membership evidence blocks old callbacks. Coordinated replacement of all
witnesses cannot be detected from this database alone.

Private pages return eight roles, check a ninth for continuation, and
refuse overflow above 32 sources per role or 64 KiB per page. Reauthorize
and recheck enrollment and revision on each handoff. Queue only an opaque
server-side cursor. Discard changed pages and restart. A dispatched reply
cannot be recalled. The verifier and private delivery transport are still
external to this fixture.

Use one saved draft UUID across Discord and dashboard before creating
roles. Compare ordered per-choice permits with the draft before dispatch
and settlement. Lost pending flags, missing receipts and substituted IDs
block progress. No role name confirms an outcome. A missing original post
is different from denied access. Ask staff to check View Channel, Read
Message History and the exact message link before offering a repost.
After an ambiguous create, show “I saved your choices but couldn't confirm
the new role. Check the server audit log for the role ID. Don't create
another copy.” The test generation sequence and parent-first protocol
must cover both editors, deletion, cosmetic refresh and background writers
before activation. The location check in #2942 alone cannot provide this.

## Writer and recovery rehearsal · #2959

[Producer checks](../../tests/unit/services/test_grant_writer_contract.py)
compare the original event, actor, authority, configuration revision and
intent with independently refreshed evidence for all nine source kinds.
The test supplies authorization and current eligibility. A real adapter
must obtain them again under the member guard. An automation removal can
release only its own rule source. It cannot revoke, restore or recalculate.
Do not promote a gateway observation to an authenticated producer event.

[Disposable PostgreSQL](../../tests/unit/db/test_grant_receipts_database.py)
also checks the role ID, revision, revocation and retirement flags against
a separate snapshot of the role ID and state. A single changed flag must
block new reservations and sealing even after all sources are gone.
Coordinated damage to both copies still requires external evidence.

A lost add or remove response stays pending unless a trusted verifier can
correlate successful delivery with the exact pending event, intent, delta
and a fresh observation in the same enrollment. The rehearsal supplies
synthetic proof. A Discord role list alone cannot provide it. Missing
proof, a different join, mixed delivery or a no-change operation needs a
separate recovery decision. No retries issue a second Discord write.

## Coordinated dispatch and recovery · #2961

Only a newly reserved batch can dispatch. Check the pending receipt before
and after refreshing the full batch. Add before removing. A timeout,
cancellation, changed permission or missing enrollment leaves the batch
for review. A database guard cannot prevent a Discord change during HTTP.

- [Menu intake](../../disbot/services/role_menu_grants.py) binds every option,
  the exact post and original selection, including unchanged siblings.
  Production needs a durable full-selection ledger and atomic refusal path.
- [Timer intake](../../disbot/services/role_timer_grants.py) requires a stable
  scheduler event, deadline and revision. A stale renewal, missing record or
  replacement membership gives no authority to remove a role.
- [Recovery](../../disbot/services/role_grant_recovery.py) accepts only a
  fully witnessed pending batch through the original producer checks. Never
  replay an HTTP call or infer proof from role presence. Missing independent
  proof, mixed outcomes and KEEP deltas require staff review.

The ledger under test is disposable. Production still requires authenticated
adapters for every writer in the conversion map, external revocation handling,
privacy and retention review, bounded remote reads and an approved cutover.
No runtime flag or startup migration enables this protocol.

### Linked menu ledger rehearsal · #2962

The PostgreSQL test binds both linked post IDs and every sibling revision
to the request, then releases the two sources in either order. The last
source alone authorizes removal. A retired sibling stops even an unchanged
selection. Recovery must re-read the full publication. A changed-only
reader cannot settle the batch. The fake publication reader and synthetic
delivery receipts remain test doubles. Real durable intake, deleted post
handling, authorization and exact membership verification still gate rollout.

### Inert transaction store · #2963

The [ledger](../../disbot/services/role_grant_ledger.py) injects a pool
into the [transaction layer](../../disbot/utils/db/role_grant_store.py).
Only disposable tests construct it. Producer binding and reservation
share a transaction. Confirm the full pending manifest in one transaction
after external verification. The service refuses generic menu submissions.
A menu adapter must lock the publication and all option witnesses.

For recovery, load the sealed selection once and derive both the ledger
and gateway from it. Check the exact projected menu and unchanged siblings
against independent receipts. Never call generic recovery for menus or
timers. Timers still require a separately reviewed recovery path.

The fixture DDL stays in tests. No production table, migration, membership
conversion, startup hook or live writer is included. The test-specific
menu ledger and synthetic permission and receipt readers are not launch
implementations. Require a reviewed storage rollout and an all-writer
cutover with the gates above.

### Producer contracts and publication locks · #2964

The menu ledger now locks the linked post and exact ordered options. It
also requires an independent sealed revision reader in that transaction.
A published message ID does not prove a revision. Verify-only menus count
already held options toward their cap without claiming them. The linked
menu fixture supplies synthetic revision evidence against the menu columns.

- [Membership](../../disbot/services/role_grant_membership.py) requires a
  separately recorded enrollment, exact join, fresh member and current
  hierarchy. It never enrolls a member on read.
- [Earned tiers](../../disbot/services/role_earned_grants.py) require a
  committed first crossing before any held-role filter, even if a menu
  already supplies access. An XP correction cannot mint another crossing.
- [Events](../../disbot/services/role_grant_events.py) bind an exact reaction
  generation, paired rule action, staff decision or entry entitlement.
  Explicit staff revocation fences subsequent grants until deliberate restore.
- Recovery is private to the corresponding adapter. Timer removal requires
  the original deadline, active generation, trusted clock and positive
  delivery proof. A later renewal invalidates the earlier callback.

These are uninstalled adapters. Production still needs first-intake records,
atomic captures at every writer, durable staff decisions and audit delivery,
explicit membership lifecycle, erasure and retention, source-specific
authorization and an independently reviewed storage rollout. Avoid overlapping
legacy and new sweeps. The earlier rehearsal sections describe their own heads.

### Enrollment and first crossings · QA38

Only a separately authorized enrollment can create a generation. Fetch the
member before opening the transaction. Spend the approval for that exact
join once, in the same transaction. An old callback cannot erase a later
enrollment even if both join instants are equal. Never enroll on lookup.

Record the first XP or tenure crossing inside the progression transaction.
An ineligible crossing consumes its tier too. A correction, new event ID,
staff restore or rule edit cannot turn it into a fresh reward. Dispatch
after commit. The earned ledger checks the sealed transition, request,
active generation and current eligibility at reservation, before dispatch
and at settlement. Generic grants cannot substitute for this path.

If a competing operation advances the revision or the request is sealed,
send the original evidence for staff review. Never refresh the revision
or infer delivery from role presence. A trusted approval store, actual
producer locks, a durable dispatch queue, review delivery, complete private
export, retention and an all-writer cutover still require separate review.
The fixture is disposable. Do not register it at startup or backfill it.

Acquire progression, configuration and exemption locks in the same order
for capture and settlement, before the member and target. Missing target
setup for an enrolled earner aborts the disposable transaction. Provision
exact targets explicitly before cutover. The private export rehearsal
includes crossing values without internal tokens. Invalidate queued pages
on insert, and refuse partial delivery if a role exceeds the bounded page.

On restart, discover committed unsubmitted crossings in pages of 32 for
one exact generation. Suppress every existing receipt, including refusal
and sealed keys. Restart pagination from the beginning after a pass for
concurrent inserts. A stale target needs staff review. Discovery never
authorizes a Discord call. Recheck all producer and ledger gates.

Allocate one durable event ID per crossed tier in a multi-level award.
Reusing the same ID for another tier aborts the whole producer transaction.
A previously witnessed tier remains a no-op even if presented with a new ID.

## QA39 integration and release gates

The first draft (#2966, cea3aba6) builds on #2965 (0ef51cd6).
The menu and intervention follow-up includes both. Use the final head and
review receipts on #2838. All drafts are held. No guild is routed.

1. Recheck main, CI, exact review receipts, service watch paths, staged
   settings, games and both paused save formats. If only runtime fixes
   are approved, review #2961 (259a2861, includes #2960) separately.
   Carry forward the low stored-level repair and Work log failure fix
   from #2966 before calling that scope complete. Recheck the new diff.
2. With explicit combined approval, prefer one worker restart for the
   reviewed cumulative candidate with an empty route map. Do not merge
   constituent branches again. No schema, settings, dashboard or site
   release is implied. Check old servers, chat, commands, Work, menu
   actions and timers. Stop on duplicate awards or unexpected grant SQL.
3. Storage preparation needs its own migration claim and review. The SQL
   fixture has no startup registration. Define least privilege for ticket
   issuance, evidence writes and erasure. Test backup and restore with
   real populated shapes using synthetic data, including unexpired
   decisions and transaction identity across restore. Invalidate old
   authorizations on restore. Check retention, staff export, deletion,
   indexes and lock pressure. Obtain separate migration approval.
4. Before activation, install a trusted ingress and durable authorization
   store. The reader must return the same frozen object for an event in
   one worker. Never reconstruct it from current state. Lock source
   revisions, publication style, eligibility and exemptions. Finish all
   nine adapters, tenure progression, audit delivery, private erasure and
   hold resolution. The final writer must check local authority before
   sending. No transaction spans Discord I/O.
5. Drain all old writers including sweeps and queued jobs before routing
   a guild. Fence that whole guild across restart. A missing route means
   legacy operation, so never roll back to an empty map for enrolled
   guilds. A paused route also stops Work and chat awards. Monitor blocked
   awards, pending age, unresolved holds and receipt failures. Disable
   new intake and preserve evidence on anomalies. Do not retry an
   uncertain write or remove another source to compensate.
6. Obtain separate enrollment and conversion approval. Recheck the exact
   join, current staff authority and the full managed role set. Only
   provision empty targets with a committed single-use decision. Send
   held or unknown roles to review. Never infer ownership or adopt names.
   Reconcile pending approvals before erasure. Opaque replay records
   expire with their original five-minute decision.
7. Supervise two linked menus in both departure orders, timers, earned
   access, revocation, stale controls, permissions and rejoin separately.
   A staff stop pauses the entire generation, including settlement. It
   cannot recall an in-flight call or prove removal. Review suppressed
   crossings too. No automatic release. Inspect private diagnostics again
   under current staff authority. Keep QA29 and paused games intact.

Before any activation an approved revert can use a freshly verified
compatible worker after game checks. After enrollment retain the fence
and roll forward under review. Never undo evidence or restore a legacy
writer as an emergency fallback.

### QA39 populated restore boundary

A disposable full backup reproduced a revoked or spent approval becoming
usable again after a restore. The rehearsal now excludes the data of
`public.grant_enrollment_approval`, retaining the empty schema and opaque
replay keys. Verify zero tickets on the destination. A physical backup
or another export tool cannot assume that filter. Keep all writers and
approval intake offline until tickets are invalidated, old decisions are
rejected and the full approval lifetime has elapsed on a trusted clock.

The backup can also predate member erasure, moderator intervention,
a payment or a Discord write. Compare independent evidence since the
snapshot before serving any member. Freeze unresolved generations.
Neither a restored hold nor its absence proves current Discord access.
Keep restore tests synthetic and use an isolated destination.

Transaction IDs on different clusters can coincide. A restored
`captured_in` may hide an already committed crossing during a matching
transaction. Never discard such a row. Repeat bounded discovery from
the beginning in a fresh transaction. Before production, design a
restore-aware transaction witness and rehearse a failover. Do not
change immutable evidence in place.

The runtime JSONB codec encodes Python values. Grant identities already
contain serialized JSON. Bind through text at reserve, pending and finish
so recovery connections see the same JSON array. Do not silently adopt
a previously double-encoded string.

### QA39 challenge round above #2970

The cumulative chain above #2965 is #2966 (cea3aba6), #2968 (c54884f2),
#2970 (02c85e5c), then the menu limits branch. Compare each against its
predecessor. Include legacy XP and timer changes in runtime review even
with routing disabled. Check exact crossings with a deleted rule and a
delayed earlier stacked callback. Confirm a timer from a previous join
cannot remove a current role. Review ambiguous legacy timers manually.

For routed menus count source selections even when another source already
supplies access. Refresh a panel after a style change. A committed earned
crossing awaiting settlement blocks a conflicting drop. Review unresolved
earnings before recalculation. Recovery of a grant requiring no Discord
write checks the complete batch and original authorization. Mixed evidence
still needs staff review. Never mark an uncertain mutation as delivered
from role presence alone.

On older versions a renewal could retain a creation time before rejoin.
If the deadline is later than that join and access is present, preserve
the row and access. Use the grant ID in the warning to inspect the original
decision and renewal history privately. Absence from the active list
does not authorize removal. A delayed single-tier XP callback can supply
its original tier if no higher verified tier supersedes it.

### QA39 confirmed earned receipts

The follow-up above #2972 (131d56f9) can report the latest unchanged
XP or tenure receipt after settlement. It checks the original producer,
source, membership, access and eligibility. A receipt lookup cannot issue
another write. Later revisions, compaction, damage or staff intervention
can prevent confirmation. Review those cases privately. Do not retry
with a new event or attach an earlier crossing to a later revision.

In #2971 two probes require unique-name adoption, which conflicts with
exact IDs. A stale new crossing aborts its producer transaction. Two
scenarios involving a newer settled source retain an unresolved earning
for review. A staff stop during an uncertain operation freezes the member.
It does not prove revocation, and another timer cannot expire through that
hold. Those cases block activation until staff can resolve the evidence.

### QA39 expiry operations above #2978

Discord can confirm removal while deleting the timer fails. The worker
attempts one expiry audit and preserves the cleanup error. Check the
original timer before granting again. Repeated permission refusals keep
the timer. A completed sweep with refusals attempts one aggregate staff
warning per guild per hour per worker using the existing private audit
route. No channel creation, member identifiers or fallback to public chat.
Missing or failed delivery consumes that interval. Restart or cache eviction
can repeat a warning. A process crash can still lose the audit. Durable
staff delivery and reconciliation are required before activation.

### QA44 · interim protection on #3000

- Menu and reaction turns refuse affected choices when a published binding
  is shared, a linked threshold exists or a timer is present. Separate choices
  remain usable. This is a refusal, not evidence that a source was released.
- Rejoin ambiguity enters private review. Timer removal uses a task-local
  single-send check. A moderator can still change access during the first
  request. Retire only the reviewed timer and preserve current Discord access.
- Clearing the last rule while the role remains in a published menu or
  reaction rolls back. Clear one setting independently if the other remains.
  This check sees bindings at deletion. It cannot protect a later rebind.
- Historical manual grants, deleted rules and direct automation changes remain
  outside this proof. No source-specific early exit, enrollment, conversion or
  routing is enabled. Verify one member with two sources, release each in both
  orders and check moderator revocation and rejoin before activation.
- Preserve migration 144 markers across restart. Drain prior writers. Recover
  forward while unresolved markers exist. See the [release checklist](feature-completion/units/role.md).

### QA43 held worker and recovery

Held #2998 incorporates #2994, #2996 and #2997. Treat as one candidate.
A server administrator can open Roles → Diagnostics → Review timers.
Choose the timer, compare the exact member, role ID and times with the
Discord audit log and other grants. Cancel if unsure. Close timer retires
only the reviewed marked row. A moderator regrant stays intact. If removal
is needed, reassess all sources separately. No automatic replay.

While a marker exists, a member menu or reaction touching that role must
wait. Block the whole swap before changing any role. Other roles remain
available. Skip marked timers when proving promotion and exclude them from
ordinary supersession. This guard cannot infer ownership of unmarked access.

The two-minute decision rechecks live authority, membership and role
under the member turn and row lock. Replacement or changed authority
invalidates it. The role-targeted staff receipt and retirement commit
together. After a lost reply check the list, access and staff history
before starting over. A missing entry alone cannot prove who closed it.
An unmarked timer spanning an uncertain rejoin still needs separate review.
Never use a tuple revision across restart or restore.

Reaction intake now has a dormant normal-mode reader for normal and burst
reactions. It requires a trusted event, fresh binding generation and
authority. No activation until durable bindings, authenticated intake,
terminal dispatch, reconciliation and live cursor behavior are verified.
Exclusive and verification reactions still need distinct source rules.

Before deployment verify fresh service watches, schema and backup,
activity and save compatibility. Drain all old writers before starting
one approved worker. Verify migration 144, startup, readiness and alerts.
Test private review and unrelated grants in an isolated guild. If unhealthy,
stop writes and recover forward on a marker-aware build. Inspect unresolved
markers and in-flight calls before considering any older version. Keep
the column and evidence. Never restore an old snapshot over player progress.
Restart invalidates pending reviews. Conversion, enrollment, activation
and live acceptance each remain separate decisions.


The candidate runs migration 144 on startup. It adds a nullable dispatch
marker to existing temporary grants. Obtain migration and release approval
before startup. This adds no historical ownership and enrolls nobody.

- Before dispatch, known permission blocks leave the timer eligible for
  another check. Immediately before removal, the worker commits a marker
  for that membership's timer and deadline. Once marked, even a final
  Discord 403 can follow a lost reply. Leave interrupted removals on hold.
  A confirmed deletion permits one conditional database cleanup retry.
- Members should check their roles before trying again. Staff should check
  current access and Discord's audit log privately. An absent role can
  allow the sweep to finish cleanup. A held role might be a moderator
  regrant. Use the private review above for marked timers. A warning
  can also fail to arrive. Never clear a marker based on age. Do not roll
  back to a worker that ignores markers while any remain unresolved.
- New controls bind the selection rules and ordered role IDs. Older posts
  ask for private confirmation of the exact additions and removals. After
  expiry, restart or a changed choice, reopen the current menu. A failed
  receipt can leave a completed change, so check access before repeating.
- Imports and scheduled time rewards retain existing tiers without proof
  of sole ownership, even in single mode. Linking a final legacy rule
  cannot establish that proof. Independent writer routes remain inactive.
  Activation still requires separate authorization and acceptance.
