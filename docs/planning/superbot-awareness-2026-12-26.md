# SuperBot Awareness

> **Status:** `plan` · Owner direction recorded. Implementation is separate.
> Extended by the [website, feature stages and AI help plan](website-stages-ai-help-plan-2026-12-26.md) (Q-0286).

## How to give the right help in the right server

**26 December 2026 · Independent review and proposed plan · For Menno and the next implementation session**

**Recommendation.** Keep one source for each decision. Let Help, Guides, the advisor and moderation ask those sources the same question about an exact action, person and destination. Treat AI as an optional interpreter. Start with accurate command guidance and safe channel links. Then fix setup advice before expanding what it can prepare.

### What SuperBot knows today

| Question | Assessment | What a user can trust |
|---|---|---|
| What commands exist? | Strong inventory, partial explanations | Most loaded command routes have text. Descriptions alone cannot promise usability. |
| What can I do here? | Partial and inconsistent | A successful runtime check carries more weight than a tier-based suggestion. |
| How is this community configured? | Strong local information, incomplete advisor input | The bot can read individual settings, bindings and health. Its setup prompt omits much of that state. |
| Where should I go? | Incomplete | A familiar channel name supplies a candidate. It does not prove access or suitability. |
| Can you prepare several changes? | Implemented for a subset | The review and staging path exists. Confidence, permission, conflict and outcome need separate treatment. |
| Why did you remove that? | Detection exists, result reporting incomplete | A rule match alone cannot prove deletion, a warning or a timeout. |
| Can you troubleshoot yourself? | Good diagnostic foundation | Use recorded decisions and scoped health findings. No evidence means the cause is unknown. |

## Evidence and limits

Fleet Manager routes to the production SuperBot repository. Its dated entry is an estate map. GitHub main checked at [0eb93674](https://github.com/menno420/superbot/commit/0eb936747de0538b5f1a2c779bfec29caaa0cba0) included #2707. The isolated test archive was [ccc7c6ac](https://github.com/menno420/superbot/commit/ccc7c6ac), immediately before the portrait availability follow-up. Claude's claimed directory was read only. At the initial review the only open PR seen was [#2644](https://github.com/menno420/superbot/pull/2644), an opt-in start message, character choice and Adventurer role. Recheck before implementation. No production data was queried. No provider request, deployment, Discord mutation or draft action was made. This is source evidence and offline testing, not live certification.

**516 focused tests passed** in three groups of 192, 118 and 206. These covered advisor selection, name matching, creation, descriptions, snapshots, Help, Guides, routing, reach, Access Map, moderation, command admission, drafts, delegated setup, review panels, exact-row application and setup operations. Pytest warned about an unset future asyncio fixture scope. The tests used the existing local virtual environment with addopts cleared. This was a targeted run. No full CI, mobile, Discord, live DB or provider test was performed.

### Experiments that change the plan

The local probe followed tests/unit/invariants/test_guides_are_true.py, disabled background work, loaded INITIAL_EXTENSIONS, built the command surface ledger before descriptions and used synthetic Discord objects. The guide invariant itself mocks command refusal. It cannot verify channel routing. Recreate these probes as tests in the relevant slices.

1. **525 command entries** across prefix and slash, with 15 hidden skips and zero construction errors. 510 had nonempty descriptions (97.1%). Only 374 had both subsystem and visibility tier (71.2%). All 525 had empty requires_perms. The builders explicitly leave this field empty. Real checks still exist elsewhere. These are route counts, not a feature count, a measure of writing quality or a mandate to expose hidden commands. Missing text included BTD6 operations and AI diagnostics. Classify intentionally internal routes before filling gaps.
2. **Delegation mismatch.** A synthetic Manage Server-only user became moderator and got !ban from bot_guide.look_up. A Ban Members-only user became user and did not get !ban. Manage Roles alone also became user. The live ban guard checks Ban Members OR the configured moderation capability and later checks the target. No ban was attempted. This demonstrates incorrect advice, not a permission bypass. The server_owner standing text also calls a guild owner the bot operator even though there is a separate verified operator path. Fix the text and test the distinction throughout tool selection.
3. **Three of ten name rules survived.** Load the 29 registered schemas, give each built-in rule its first exact token, add the staff category and set channel view/send/embed false. Only logging.mod_channel, logging.cleanup_channel and logging.audit_channel survived. All three unusable channels still became suggestions. The seven drops were logging.rules_channel, onboarding.welcome_channel, general.main_channel, commands.bot_channel, counting.channel, economy.announce_channel and moderation.staff_category. This measures rule compatibility on one fixture, not a real-world acceptance rate. Tests that supply an idealized registry miss the drift.
4. **Review can give false reassurance.** setup_advisor_review.review_draft(guild) recollects structure and runs suggest. It does not compare the staged rows. Injecting an empty result with one dropped recommendation produced a successful “your setup looks good” summary. That is distinct from the main Smart Suggestions panel, which does show a dropped count. A fault or no match must never imply readiness.
5. **The provider boundary needs a filter.** _snapshot_to_prompt included the synthetic invisible channel name, ID, category field and test topic. It omitted bot_can_view. Gateway secret redaction does not establish permission to transmit a name. The test stopped at serialization. It does not show that private data was actually transmitted.
6. **Schema validity is weaker than target validity.** A fabricated logging.mod_channel bind with ID 999 survived _validate_ai_payload without a candidate set. At apply, binding_mutation.set_binding validates authority and records a ResourceStatus, which can include missing or invalid. setup_operations._apply_binding returns applied after a successful write. Test the entire reviewed path with a disappearing target before claiming an end-to-end defect. A saved problem and a working destination deserve different receipts.

### Recent work worth keeping

| Merged work | What the next changes should reuse |
|---|---|
| #2690–#2697 | Effective cleanup coverage, task discovery, bulk channel preparation, preset routing and target checks, grouped resources, quick checks, private member home, Showcase evidence. Preserve the separation between resource count and draft action count. |
| #2698–#2700 | Visual plan, exact reviewed rows, old and new values, explanations and progress. A draft row can keep its ID while changing sequence. Compare the reviewed version, not just the ID. |
| #2701–#2702 | Health and permission cards, explanations before opening a repair. Expand the actionable findings behind these cards. Keep accessible text equivalents. |
| #2703–#2705 | Opt-in announcements, private guides and handy commands, personalized dashboard. Resolve live examples when rendered. Retain curated learning order, favorites, hidden games and private delivery. |
| #2706–#2707 | Limited portrait trial and early AI-off explanation. Apply the same early availability check before asking for a setup description. Update at b5004989 during review — #2709 redraws reported cards and #2710 opens the trial across servers from level 5. Recheck eligibility just before use. |
| #2644 open | Add contextual guide entry to the existing start flow only when present and authorized. No competing onboarding state or automatic role grant. |

## Architecture and ownership

Paths below are relative to disbot/ unless marked otherwise. The June diagnostics programme in docs/health/bot-awareness-implementation-plan.md is recorded complete. Use the historical access plan in docs/planning/adaptive-setup-access-routine-platform-2026-06-08.md as background and extend the [visual plan](visual-experience-plan-2026-12-26.md) through this follow-up. Keep docs/NEXT-TASKS.md as the single priority list. The following order is proposed for this initiative.

| Owner and source | What it knows and when | Consumer and gap |
|---|---|---|
| core/runtime/command_surface_ledger, command_manifest, panel_manifest, manifest_reconciliation, command_descriptions | Loaded commands, route kind, names, classification, signatures and declared checks at boot | Rebuild after extension changes. Join to existing subsystem and hub identities. Do not copy all routes into AI instructions. |
| utils/command_texts, services/help_catalogue, help_overlay, help_projection | Curated explanations, hubs, display and server overrides | Display is distinct from execution. Use advertised action checks already used by views/finder and views/settings/destinations. |
| services/task_finder, guides, views/finder | Task phrases, editorial sequences, examples and per-reader filtering | Guides checks live commands, permission declarations and guild-wide routing with everywhere=True. A guide can teach a feature that is locally blocked. Label it and resolve the destination. |
| services/bot_guide, bot_knowledge_service, ai_tools, ai_tool_catalogue | Command search, identity, recent denials, scoped tools | find_bot_command uses only tier. Reuse intent search but project authorized results before returning any names, examples or menus. Apply this to injected catalog blocks as well as tools. |
| services/ai_instruction_service, ai_context_service, ai_reply_context, ai_natural_language_policy, ai_orchestration_policy, ai_permission_service | Current turn, bounded reply context, eligibility to answer, cooldowns and budgets | AI eligibility is separate from ability to execute an action. Recheck current reader and audience for quoted or remembered results. |
| services/ai_introspection_service, ai_diagnostics_service, ai_readiness_service, ai_config_projection_service, ai_gateway | Scoped tool catalog, settings, policy, task health and provider routing | Keep AIConfigSnapshot and docs/ai-config-ownership.md. Expose sanitized user, guild and operator views separately. |
| core/runtime/command_access, services/command_access_service, command_routing, command_reach, cogs/bootstrap_access_cog | Invocation admission, saved modes, guild/category/channel rules, public vs private reach | Preserve bootstrap exceptions, slash and prefix differences. A private launcher cannot authorize public output. |
| governance/resolver, execution, dependency, cleanup, services/access_projection | Policy, configured capabilities, dependency and cleanup resolution, decision chain | resolve_feature_access already composes policy owners. Availability axis is skipped. A representative feature command or simulated tier cannot answer exact target authority. |
| services/guild_snapshot, channel_slots, channel_types, channel_recommender, core/runtime/bindings, guild_resources | Structural snapshot, chosen slots, routing presets, intent scores, resource IDs | Rank names only after filtering. Read effective config from its owner. A preset type is not a content restriction. |
| services/setup_plan, setup_ai_advisor, setup_natural_language_advisor, setup_advisor_review | Rule matches and optional model suggestions | Two schema validators and multiple scoring systems can drift. Share validation and evidence. Keep human priorities separate from name matching. |
| services/setup_access, setup_session, setup_draft, setup_operations, setup_review, setup_capabilities, views/setup | Delegation, progress, staged changes, preflight, review, apply and receipts | Preserve wizard sections, review panels, mutation pipelines, audit and recovery. No extra AI draft store. |
| services/setup_readiness, setup_diagnostics, resource_health, readiness_repair | Per-feature readiness, missing resources and safe previews | Reuse for verification and change summaries. Current findings are stronger evidence than no advisor output. |
| services/automod_config, automod_service, cogs/automod/listener, cogs/cleanup_cog, cleanup/word_filter, moderation_service, counting rules | Effective rules, verdicts and actual actions | Capture outcomes at the existing enforcement point. Explain after enforcement. Never have the model rerun a rule. |

## Decisions and constraints

**Owner, 26 December.** Fix command guidance and safe channel links first, then setup. Optional external setup analysis may use public structure and individually selected names only after preview. Exclude private areas. This approval covers documenting and merging the plan. It does not enable any provider or authorize runtime changes. The implementation sequence below is a recommendation within that direction.

Keep Q-0201. The AI proposes and a person commits. Preserve Q-0278 quiet defaults and Q-0285 visual work. Keep [member privacy](../operations/member-experience.md), [AI ownership](../ai-config-ownership.md), [usage accounting](../operations/usage-meter.md) and [Showcase preservation](../audits/showcase-followup-2026-12-26.md). The existing Showcase draft, ticket, event, roles and panels remain untouched. Use synthetic fixtures first.

### One decision, several audiences

```mermaid
flowchart TD
  A["Loaded commands and panels"] --> B["Resolve exact intent and route"]
  C["Guild settings and live permissions"] --> D["Access projection and action checks"]
  B --> D
  D --> E["Safe explanation and verified destinations"]
  E --> F["Help, Guides, Finder and AI"]
  E --> G["Optional proposal and review"]
  G --> H["Fresh checks and existing writer"]
  H --> I["Read back result and report"]
  J["Moderation verdict and actual outcome"] --> E
  I --> K["Existing health and usage records"]
```

Add an action-specific read path beside resolve_feature_access in services/access_projection.py. Keep the existing feature map for broad diagnostics. Build on its reason codes and source_chain. Do not copy the whole access map per button or recursively call Help from the projection. The runtime guards and action services remain authoritative. Where a callback encodes a rule, extract only its pure predicate and call it in both places. Never dry-run a command, invoke a mutating check or spend a cooldown to answer a question.

**Proposed input.** Guild, actor, origin, candidate destination, exact action ID, invocation type, intended result audience, optional target and relevant runtime revisions. Use the existing manifest identity and qualified path plus kind. Link aliases and EN/NL phrases to it. Map non-command actions to existing panel actions or task IDs. A role menu and deleting a role need separate decisions.

**Proposed output.** A frozen action decision with discoverability, safe explanation, eligibility, local availability (allow, deny, unknown), public/private reach, reason code, safe recovery, verified destinations and allowed preparation level. Keep internal evidence, observation time, revision and expiry separate from the public projection. Unknown permissions can yield generic help but never a positive promise, target disclosure or enabled action. An explicit denial wins. A hidden action may have no public explanation. Distinguish presentation preferences from security restrictions.

**Evaluation.** Resolve exact route and current scope. Check command admission, place rules and feature visibility using the invocation's existing precedence, including recovery commands. Evaluate Discord or capability alternatives, target hierarchy, effective bot permissions, dependencies, configuration and known limits. Include private delivery and downstream public effects. Separate a user-level cooldown from a location failure. If evidence conflicts, suppress the shortcut and record a bounded diagnostic. Never reuse an earlier allow to execute.

**Freshness.** Cache the immutable catalog by build and extension generation. Keep guild resource indexes by guild and revision, with event invalidation on channel/category edits, moves, deletion, role hierarchy, permission changes, updates to bindings, settings, access rules, feature load and panel changes. Invalidate descendants on parent change. Reconcile missed events using existing health jobs. Start with request-local member checks. Do not share rendered results across people. Read permission, target, limits and draft state again on every consequential click. DMs require explicit guild selection and fresh membership for guild-specific material.

### Command assistance and discovery

| Level | Offer | Gate |
|---|---|---|
| 1–2 | Purpose, syntax, arguments, result, public visibility, real costs and limits | Derive from the live route and curated command_texts. No guessed defaults. |
| 3 | Personalized example or destination | Only after checking the precise action for the reader, channel and response audience. |
| 4 | Open an existing menu | Recheck the actor and context on click. Prefer an ephemeral panel for private work. |
| 5 | Prefill a supported action | Only an existing typed, approved adapter. Validate values and show effects, current value and confirmation. |
| 6 | Grouped proposal | Only supported setup operations through the existing draft and review. No general AI macro executor. |

Use the same resolved action in Help details, Guides, Finder, Settings destinations, private launchers, My SuperBot, suggested tasks and both AI search paths. Keep guided stories curated. Generate example syntax and availability per request. A new command enters the boot inventory automatically. Add validation for missing owner, stale guide references, alias collisions, malformed examples, side effects, response privacy, missing action checks, setup links and unknown reasons. Start with warnings for historical gaps. Fail CI on new unsafe claims or broken examples. Report hidden, internal, unsupported and user-facing denominators separately.

A slash mention requires a registered command ID and correct path. It guides the user to the command. A button can open a panel or a modal through an eligible interaction. A model reply cannot impersonate an invocation. A slow AI turn should offer a subsequent button for a modal. Enforce application command overrides and supported interaction contexts. See Discord's [message formatting](https://docs.discord.com/developers/reference#message-formatting), [interaction responses](https://docs.discord.com/developers/interactions/receiving-and-responding) and [command permissions](https://docs.discord.com/developers/interactions/application-commands#permissions). If the effective restriction is unknowable, describe the option conditionally and omit a guaranteed link.

Keep ai_setting_proposals.OFFERED at its existing eight choices covering welcome, goodbye, quiz duration and thanks points. Preserve the SettingsMutationPipeline and the open_support_ticket request, confirm and audited ticket mutation flow. The general AI setting tool excludes roles, permissions, moderation, coins, deletion and global settings. A setup-specific resource proposal is a separate, restricted existing path. New poll, giveaway, event and temporary role builders start as guided navigation only. Adding write adapters requires a separate owner decision and tests.

**Examples with fictional channel names**

| Situation | Suggested private response |
|---|---|
| Member asks “Waar kan ik vissen?” in an excluded room | “Je kunt vissen in #vijver. Gebruik daar !fish.” Show a real mention only after validation. |
| Manage Roles only, target not chosen | “I can open role management. Choose a role and I’ll check whether both of us can manage it.” |
| Bot cannot post anywhere suitable | “I couldn’t verify a place to fish right now.” Offer private game instructions if available. Give staff the exact missing permission privately. |
| Returning player | “Continue your adventure” only for their own live session after membership and destination checks. Respect hidden games and notification preferences. |
| Owner asks what a setting changes | “This moves future level-up notices. Existing posts stay where they are.” Show this only if supported by the actual writer. |

### Safe destinations

Place candidate ranking beside command_routing, with access_projection checking one candidate at a time. Return bounded typed results. Avoid access → routing → access recursion by separating enumeration from the read decision. Apply the same approach to content policies with their own eligibility evaluator.

1. For a wrong-place denial only, collect an explicit allowed destination, live feature binding, configured routing, confirmed purpose, accessible category and finally inferred matches. Treat an exclusive binding as a constraint. Use channel_recommender only for ordering. Never route a server-wide denial, cooldown, unavailable feature or missing member permission around its cause.
2. Filter before rendering or model use. Verify same guild, live ID and kind, visibility to the requester and output audience, member send or invocation rights, bot action-specific rights, effective parent and overrides, command and feature policy, roles, membership gates, restricted content and target constraints. Check threads for membership, archived or locked state and thread posting rights. Do not suggest a forum parent as a normal text channel. Skip unverifiable cases.
3. Exclude origin, visited IDs and duplicates. Rank deterministically and show at most two viable links. Stop if none qualify. Offer a private explanation or allowed alternative without executing the blocked public action. Prefer ephemeral interaction replies. For prefix denials respect quiet cleanup, opt-in DM policy and delivery failures. A short public reply must be safe for everyone present. Never fall back publicly with private details.
4. Replace name-only redirects at governance/__init__.py and the bot1.py prefix feedback boundary incrementally. Cover bootstrap_access_cog prefix and slash refusals and cleanup separately. Maintain a single response owner via core/runtime/refusals. A silent denial stays silent. The existing helper lacks a requester and resolves by default channel name. It cannot certify destination access.

### Setup and adoption

**Current flow.** The launcher and cogs/setup/_describe_entry collect guild_snapshot. The snapshot contains structure and some bot permissions. Settings are schema defaults. Bindings are definitions and hints. Readiness detail is omitted from _snapshot_to_prompt. The deterministic path uses channel and category tokens, keeps the strongest match per slot and ignores free text. The description entry explains this fallback. The factory defaults to deterministic. SETUP_ADVISOR_PROVIDER selects the adapter. Missing OpenAI credentials or a reserved Anthropic adapter fall back. The normal gateway separately resolves SETUP_SUGGEST via task override, configured route or default provider, with possible fallback. A provider label alone cannot certify who received data. Guild AI-off returns to deterministic matching. Other degraded results may contain only dropped items. No live provider settings were inferred.

The existing review supports high-confidence selection, review, rejection, create-name editing and deterministic rerun. operations_from_recommendations translates bind and create recommendations. It does not map every setting or automation already supported by setup_operations. The suggestions section is replaced on staging after setup_access checks. setup_draft protects conflicting custom rows and returns conflicts, but the AI panel does not consume that result. Replacement spans separate database operations. Distinguish staging conflicts from apply-time protection. Keep exact reviewed sequences, lock, actor checks, per-operation audit and retry handling.

**Proposed journey**

1. Choose local analysis first. Read effective configuration, persistent panels, existing jobs, setup session, draft and relevant diagnostics through current owners. Mark saved, inherited, default, missing, stale and unknown separately. Never infer absence from a failed read.
2. Collect goals and match existing resources. Ask only questions that change a decision. “Is the tavern for roleplay or general chat?” Save a correction only when explicitly confirmed. Prefer existing bindings. If no owner exists, defer persistence until a scoped, versioned setting has edit, reset, deletion and migration support. Store guild, resource ID and purpose, never the chat transcript. Names survive renames by ID. Deleted IDs cannot migrate to a namesake.
3. Optional AI preview lists exactly the public structure and selected public names to transmit, provider choices including fallback and optional owner-supplied goal. Default to opaque per-request labels. Exclude private categories and descendants, restricted channels, staff roles, topics, raw IDs, member lists, history, tickets, tokens, private settings and logs. Verify public visibility locally even for an owner. Unknown means excluded. Sanitize goals for private references. Preview the final payload after filtering. Reconfirm if data or recipient changes. Keep analysis local when exclusions or consent cannot be enforced.
4. Treat names, descriptions, user content and stored text as untrusted data. Cap lengths and list sizes, disable mentions, separate instructions from data, validate a strict schema and map only issued labels back to local IDs. Never let provider text supply an executable command, approval, ACL, URL or invented channel link. Render reasons from verified evidence. A guessed purpose stays a guess.
5. Compile both paths through one validator. Confirm a real slot, supported operation adapter, exact target type, candidate membership, writer authority, bot capability, privacy and existing intent. Preserve healthy existing choices. Mark conflicts and ties for review. Reject unsupported create types and null bind IDs. Distinguish provider confidence, evidence strength and operational risk. Never bulk-select a confidential destination, overwrite, permission grant, public post or destructive change just because confidence is high.
6. Group by user outcome and dependencies. Show existing versus proposed values, why, required permissions, risk, skipped items and downstream effects. Allow individual opt-out, edits and dependency recalculation. Apply only the reviewed subset through existing services. Block stale rows, concurrent replacement, wrong actor or guild, expired interactions and target changes. Recheck permissions before each effect. Duplicate clicks must not duplicate resources. Use transaction or compare-and-swap protection where staging can race.
7. Verify by rereading actual binding status, effective permissions and readiness. Mark applied, verified, unchanged, blocked, failed, uncertain and dependent skips separately. Retain failed work and retry only what remains safe. Never imply rollback of sent posts or created resources. Offer repairs through readiness_repair. No live test posts without permission.

**Example review card · fictional server**

> **Gaming night · Check changes**  
> Keep the current welcome room and event panel.  
> **Ready for review** · Connect level-up messages to #levels. No destination is currently set.  
> **Your choice** · Fishing fits both #games and #pond. Pick one or skip.  
> **Blocked** · The bot cannot post to the selected staff log. No public substitute will be used.  
> **Unchanged** · Three existing selections are already healthy.  
> Review ready items · Edit choices · Explain · Leave draft

| Starting point | First useful result |
|---|---|
| Empty server | Ask goals, prepare supported creation and binding steps in dependency order. Show unsupported steps as guidance. |
| Existing server | Reuse resources. Suggest only confirmed gaps and explain ambiguous names. |
| Old installation | Compare effective legacy settings and current bindings. Show conflicts and reversible migration previews. No automatic backfill. |
| Interrupted setup | Resume existing choices and outstanding work. Rebase against changed state without erasing someone else's changes. |
| Restricted installation | Show what works now and the smallest additional grant per action. Keep safe private controls. Never request Administrator as a shortcut. |
| Changed community | Compare findings against last verified state and confirmed intent. Offer targeted repairs, ignore or snooze. |

### Moderation, cleanup and clear receipts

Current Automod covers spam, cross-channel bursts, duplicate content, invite links, caps and mass mentions. The invite switch is off by default. Check effective settings and exemptions. An exempt channel alone does not grant permission to advertise there. Cleanup handles blocked commands, prohibited words and historical cleanup filters such as links, embeds and attachments. Counting has its own format rules. No general live per-channel GIF, arbitrary media, image-only or URL destination policy was established in the inspected paths. AI image safety checks and channel game presets do not supply those policies. Introduce any new content restriction only as an explicit separate owner choice with corresponding enforcement tests.

Keep deterministic enforcement first. The Automod listener currently discards the auto_delete boolean and warn outcome. auto_delete treats already absent as success for audit. Preserve compatibility while recording distinct deleted, already absent, failed and unknown outcomes alongside warning and escalation results. Attach rule identity, policy source, action ID, optional approved public reason, safe appeal route and delivery outcome. Consume once after the pipeline settles. Suppress duplicate guidance across stages. Avoid raw messages, URLs, internal thresholds, detector details and evidence in notices, provider context and metrics.

| Verified outcome | Suitable guidance |
|---|---|
| Invite actually deleted and guild-wide restriction confirmed | “I removed your invite. This server doesn’t allow Discord invites.” Include a staff contact only if configured and accessible. |
| Delete failed, warning recorded | “Invite links aren’t allowed here. A warning was recorded.” Notify authorized staff of failed cleanup through the existing diagnostic path. |
| Content rule unknown | “I can’t verify where GIFs are allowed.” No fictional #memes suggestion. |
| Newly supported GIF rule in a future release | Link a destination only if that exact content type is allowed there for this author and no stricter rule applies. |

Preserve silence by default where configured. Recommend optional first-occurrence guidance with a per-guild, member and rule cooldown, private where available. Prefix messages cannot receive an ephemeral interaction response. Do not send unsolicited DMs or publish a private failure. Localize approved templates with EN/NL fallback. Consider channel overrides, quiet repeat handling and existing appeal controls before adding new buttons.

### Diagnosis, maintenance and cost

Use current governance traces, refusal codes, bot_knowledge_service recent denials, setup diagnostics, resource health, existing scheduled work and AI readiness. For “why did you ignore me?” distinguish observed denial, missing evidence and current state. Never reconstruct historical permissions from current roles. Store only necessary correlation, reason, coarse time, outcome and policy version under current retention. Keep actor-scoped evidence separate from shared operational totals. Respect deletion and opt-out. Revalidate access on every read. Do not expose OAK tokens, private economy data, profile choices, moderation evidence, AI memory, credentials, logs or other communities.

| Audience | Maximum useful detail |
|---|---|
| Member | Own reason, safe alternative, own eligible activity or privacy control. |
| Delegate | Only authorized actions and resources within the delegated scope. No unrelated staff diagnostics. |
| Guild administrator or owner | Guild findings, affected visible resources, minimal grant and repair preview subject to the actual action gate. |
| Verified global operator | Existing platform health, sanitized task failures and aggregates behind operator checks. Guild ownership never implies operator access. |

Deduplicate health findings by guild, resource, rule and relevant revision. Compare last verified state with current state. Group category-wide changes and show impact on associated panels, jobs and bindings. Resolve findings only after verification. Suppress intentionally ignored findings until facts change. Start with an on-demand “Since last check” section on the existing health card. Recurring alerts and weekly summaries remain off unless chosen. Keep hosted worker outage monitoring separate.

Use direct resolution and cached catalog search before optional AI. Deterministic help, channel links, routine moderation, readiness and all validation must consume zero provider calls. Use AI only for ambiguous goals or complex explanation after scope filtering. Bound candidates, time, tokens, retries and per-person and guild cost through current gateway, limits and Usage Meter. Recheck before fallback. On timeout, budget exhaustion or disabled AI, retain deterministic choices and tell the user which input could not be used. Avoid per-channel DB reads inside command loops. Bulk-load scoped facts, limit concurrent reads and cancel expired work. Benchmark cold and warm paths at five guilds and a synthetic large guild. Avoid blocking the event loop.

### Product ideas and trade-offs

- **Now** — one contextual “Explain” control with screen ID, selected action and revision. Show local answers first. Add “What works here?” as a filtered view of existing Help. Give an owner a private permission-impact preview with explicit unknowns. Simulated roles cannot certify individual overrides.
- **Next** — attach a short reason to the most important recommendation, such as “you selected this room last time”. Add a “keep this choice” correction and a preview of what would stop working before disabling a feature. Allow a private return-to-task link after a missing permission is fixed, with fresh checks.
- **Later** — home-language vocabulary, reusable templates containing intent rather than copied IDs, and opt-in change summaries. If enough evidence accumulates, suggest consolidating duplicate panels. Never infer community purpose by reading messages.
- **Defer** — a general AI executor, arbitrary command strings, unsupervised repair, model-scored punishment, unrestricted history, embeddings or a vector database. At the current scale they introduce more validation, privacy and maintenance burden than demonstrated retrieval benefit.

## Delivery and acceptance

| Slice | Reviewable change | Exit condition |
|---|---|---|
| 1A | services/access_projection, bot_knowledge_service, bot_guide and ai_tools. Correct identity and project exact action eligibility for role management, ban and fishing. | Reproduce the tier mismatch before fixing. Compare both AI paths to real guards with no new privileges. |
| 1B | command_routing, command_reach, governance feedback, bootstrap guards and refusal presentation. Pilot safe fishing links. | No name-only recommendation, hidden link, denial loop or duplicate response. Cover prefix, slash and private alternatives. |
| 1C | Guides, Help, Finder, Settings, My SuperBot and manifests. Add coverage reporting and contextual examples. | Shared decisions and explicit scope labels. New routes cannot silently add stale examples. |
| 2A | setup_plan, setup_advisor_review, setup_ai_advisor and guild_snapshot. Correct misleading empty results and schema drift. | Run all ten rules against real registered schemas. Map welcome.channel via its actual setting only when supported. Use counting's existing workflow. Retire unsupported mappings with explicit guidance. No invented bindings. |
| 2B | setup description, launcher, review and gateway payload boundary. | Provider-off and no-consent make zero calls. A captured fake-provider payload contains only permitted fields. No private metadata anywhere in the fallback chain. |
| 2C | setup_draft, setup_operations, final_review and health. Reuse current configuration and review by goal. | Verify partial success, stale edits, conflict counts, rollback limits and missing targets. No loss of manual rows. |
| 3 | Automod, cleanup and counting receipts, then optional guidance. | Failed deletes never claim removal. No unsupported content policy or duplicate notices. |
| 4 | Health, repair, onboarding and return visits. | One private digest per real change on request, no unsolicited traffic, verified repairs and no hidden activity disclosure. |

Land one independently reversible change at a time. First compare old and new decisions in tests. Then enable one caller at a time. On mismatch disable the suggestion and retain safe generic help. Do not restore an unsafe redirect. No schema migration for the first slices. Any later purpose storage needs a versioned, additive migration, empty-safe reads, scoped writes, explicit reset and rollback before adoption.

**Acceptance matrix.** Use parametrized fixtures, pairwise combinations and exhaustive negative cases for permissions and confidentiality. Cover ordinary and trusted members, Manage Roles only, Manage Messages only, timeout only, Ban Members only, Manage Server only, configured capability only, admin, non-operator owner and operator. Cross public, hidden, read-only, inherited, explicit override, command-only, restricted category, locked and private thread, forum, DM and wrong-guild contexts. Repeat with missing bot rights, disabled feature, configuration gaps, provider-off, quota exhaustion, cold cache, renamed or deleted destination, changed hierarchy, expired modal, stale panel, replay and concurrent editing.

Compare Help, Guides, Finder, AI, Settings, persistent launchers, direct invocation, setup and moderation where applicable. Compare the same action, scope, target and audience. An explanation may remain available when execution is blocked. Require an explicit reason for legitimate differences. Assert absence of private names, IDs, counts, links and sensitive values in output, mock provider requests, rendered fallbacks and logs. Test adversarial channel names, nested categories and changed permissions after preview. Run the existing guide invariant with a second suite that does not mock routing away.

**Measures.** Report catalog descriptions, reviewed examples and action coverage over eligible routes. Measure valid links over all links shown separately from recoverable denials receiving a valid route. Require zero unauthorized or unverified links, zero privacy leaks, all revocations blocked, zero routine provider calls and no duplicated writes in the matrix. Track unexplained surface differences, p95 response time, database reads, provider attempts/tokens, unique accepted suggestions over reviewed suggestions, verified changes over approved changes and owner clicks per completed task. Baseline before setting latency targets. Use bounded reason and outcome labels in existing usage reporting. Keep raw IDs, channel names and text out of metric labels. Follow the [Usage Meter](../operations/usage-meter.md) retention and coverage caveats.

**Live acceptance when separately authorized.** Use a disposable guild and both test accounts. Start through SuperBot. Record native Discord handoffs and mobile readability. Test hidden and visible namesakes, revoke a grant with a panel open, then restore temporary fixtures. Keep Showcase and its seven draft actions intact. Pilot one returning community read-only before wider adoption.

**Open decisions.** Keep current delivery rules until the owner chooses how often accidental violations should be explained. Decide separately whether to add GIF/media restrictions, which extra typed action builders to permit, and whether confirmed purposes without an existing binding should persist. No expansion is implicit in this plan.

**28 December progress.** #2711 and #2712 implemented exact action checks and the
[fishing pilot](fishing-destinations-2026-12-26.md). Compare real prefix, slash and panel
outcomes after revocation before adding another destination. #2715, #2717 and #2723 changed
setup advice, consent and save outcomes. Use the [payload tests](../../tests/unit/services/test_setup_advisor_payload.py)
to check changed visibility and stale selections. Keep the local path usable when external advice is off.

## First implementation prompt

Historical assignment. Check the progress above before using any part of it.

```text
Continue menno420/superbot. Implement the first small command-guidance slice from docs/planning/superbot-awareness-2026-12-26.md. Begin with Fleet Manager boot, router and SuperBot entry. Read current SuperBot instructions, live state, NEXT-TASKS, claims, open PRs, recent cards, access_projection, command_reach, command_routing, help_projection and the owner decisions in the plan. Check #2644 and newer work. Use an isolated current checkout and the repository claim, session card and PR workflow. Never alter another session's checkout.

Reproduce the Manage Server-only !ban suggestion, Ban Members-only under-discovery and Manage Roles-only mismatch using a loaded command ledger, real declared checks and synthetic actors. Check the separate configured-capability path, target hierarchy and bot rights. Fix the guild-owner/operator standing text. Add a read-only exact-action decision beside the existing access projection for these examples and !fish. Reuse shared predicates. Apply it to find_bot_command and the matching injected command knowledge. Compare against Guides, Finder, Help and direct guards. Do not broaden execution rights or expose hidden commands.

Start safe destination work with a tested !fish wrong-channel case. Accept a bound or explicitly routed destination only after fresh visibility, send, bot, routing, feature and audience checks. Suppress unverified name-only links and duplicate replies. Preserve quiet mode. If wiring requires a separate PR, deliver a tested first slice and record the precise remaining callers. Test revocation, private rooms, inherited denies, DMs, wrong guild, absent targets, provider-off, unknown checks and loops. Run focused tests and repository gates. Report measured differences and reviewable changes. No paid calls, live server changes, deployment or draft changes. Leave implementation PRs for review unless separately authorized. Setup follows command guidance and safe links. Optional external setup advice is limited to previewed public structure and selected names, with private areas excluded.
```
