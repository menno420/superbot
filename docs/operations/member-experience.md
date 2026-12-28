# Member experience and privacy

> **Status:** `reference` · 2026-12-25

## Community experience directive

**Owner direction · 25 December 2026.** Make SuperBot the everyday way to run and enjoy the owner's and friends' roughly five active servers. A large server here means many channels, roles and activities even with a small regular group. Support growth through reusable services and measured limits. Do not depend on a busy server to make an activity worthwhile.

**The test of success is whether people can finish a task in Discord, in their own words or with controls they can find, seeing only what is useful and allowed for them.** Give owners, delegated moderators and ordinary members equal attention. Split the next workday roughly evenly between testing and implementation. Preserve familiar routes and existing installations. Fix privacy, permission and lost-progress failures before adding convenience.

### Test through SuperBot first

**Owner direction · 26 December 2026.** Make everyday server work easier and safer through SuperBot than through Discord's own settings. Treat every setup step, test and cleanup as a chance to find friction. A tester who knows a hidden command should also check how someone would discover it.

1. Start with the person's goal in ordinary language. Use a read-only question or preview for a consequential action. Record whether AI actually answered, selected a tool, opened an unrelated panel or stayed quiet. Keep the current AI settings.
2. Try a written slash or prefix command. Check deterministic Help search separately with the same wording. Then try the visible menu or buttons. Compare steps, clarity, privacy and where a refusal leaves the person. Once a change succeeds, verify its result instead of repeating it through another route.
3. Use Discord's own controls only for a necessary step. Record the exact blocker as missing functionality, poor discovery, confusing instructions or an intentional permission boundary. For example, SuperBot cannot grant itself Manage Roles. Explain the minimum permission and role order, return to the same task and restore temporary grants. Never suggest Administrator as a shortcut.
4. For irreversible actions, show the exact target, scope, known impact and limits of the information. Offer cancel, bind confirmation to the requester and recheck current authority and target before applying through the audited service. A role name alone may be ambiguous. A cached count of zero does not prove a role is unused.
5. Record the actor, channel, deployed version, route, evidence and next step in the existing acceptance record. Check refusal as an ordinary member, loss of a delegated grant and recovery as a returning owner. Verify fixes in Discord, including what the other account can see. Preserve existing activity and preferences. Testing authority stays within the approved fixture and does not change automation defaults.

### What people should be able to do

| Person | Start with a real task | How to tell it worked |
|---|---|---|
| Owner | On a phone, organize a game category, move an existing channel and offer an opt-in role | Preview what will be reused, moved or created, explain missing rights and hierarchy, change one choice or cancel. An approved retry creates no duplicates. |
| Moderator | Find where a command is disabled, review a filter and understand a refusal | Show only authorized actions. Recheck after role loss, offer the permitted alternative and leave an audit record of any change. |
| Member | Ask in Dutch or English for a catch log, game stats or a short game with friends | Offer a relevant button, open personal results privately, show when a click would post publicly, and return to the same results. No accidental cast, invitation or wager. |
| Returning member | Resume play or participate in a shared goal | Find a saved activity without taking a turn, recover after a missing channel and see how to contribute even when nobody else is online. |

### One set of actions in Discord

- Treat AI as a primary way in. Let people ask naturally in their language, refine an ambiguous request and continue through buttons. Keep slash, prefix and menu routes useful when AI is off, unavailable or over quota. Avoid competing replies and duplicate work when a message resembles both a command and a question.
- Use the existing task finder, Help projection, command access policy, AI tool registry, setup drafts and runtime services. Resolve a destination once, check access for the current actor and channel again at execution, and apply the same privacy, cost, confirmation and audit rules across routes. A guessed intent never grants authority. Test the search box independently of AI chat.
- Keep routine moderation and setup inside Discord. Use explicit, auditable rules for repetitive work. Show impact and recovery before consequential changes. Escalate ambiguous or sensitive cases to people. The extent of unattended management remains undecided.
- On first open, favor a few useful actions. Keep a searchable route to all permitted features and a clear way to restore hidden choices. Hiding is personal organization, separate from access and privacy. Shared cards must not reveal private preferences. Show who can see a result in ordinary words.
- Preserve Guided and Compact. First test a simple guided start and a personal start with favorites and resume. Compare Explorer, Gaming and Management as optional arrangements of the same entries. Put layout within reach of Customize. A suggested server default should yield to explicit member choices. Preview, reset and migration must preserve pins, hidden games and privacy. Template names and the new default are proposals.
- Aim for three choices or fewer after entry for common destinations. Record actual clicks, typing, time, dead ends and public replies. Verify Back restores context, Home is predictable, Close is available where useful and expiry names a usable reopen route. Check narrow screens, text labels without emoji and keyboard navigation. Do not trade a safety confirmation for a shorter path.

### Existing servers and reasons to return

Start with a populated QA fixture as well as a fresh install. Reuse the [owner checkup design](../planning/wishes-designs-2026-12-25/ai-helper.md) and [server template work](../planning/wishes-designs-2026-12-25/server-templates.md). Inventory existing channels, roles, bindings, legacy panels, overlapping bot replies and disabled features. Distinguish intentional choices from missing resources. Preview keep, reuse, repair and skip per item. Test cancel, repeated apply, partial failure and recovery. Preserve permissions, economies, adventures and member settings. Review one named active server only once its scope is agreed. No fleet-wide reset.

For engagement, first test a small shared weekly goal that can accept existing fishing, mining, farming or quiz outcomes. A solo player can contribute, a late arrival can join, and a retry counts once. Respect opt-outs and quiet delivery. Measure returns and completion separately from message volume before expanding to cooperative events, shared adventures, seasonal challenges or unlocks.

**Open design choices.** Proactive owner suggestions, conversation sessions, behavior-based rearrangement, unattended changes and the first real integration server remain proposals. No background profiling, automatic reconfiguration or new notification defaults follow from this directive.

See [the next test sequence](../planning/test-round-plan-2026-12-24.md#community-discovery-round) and [the ranked work list](../NEXT-TASKS.md).

## Starting points

- Shared Help stays general. **My SuperBot** opens a private response for the person who clicks.
  The prefix myprofile launcher is caller-bound. Use /myprofile again after a timeout.
- /profile is the member card others can see. /myprofile is personal. A hidden leaderboard or XP
  record suppresses public rank, level and title on the member card even when asking about yourself.
  Earlier posts are unchanged. Visibility is separate from opting out of earning rewards.
- My menu and customized /help show favorites, categories and games. All features and Find something
  ignore personal hiding while retaining current access checks. Direct commands remain available.
  Use Customize to hide, restore, pin, unpin or reset pins and hidden items. Hiding removes a pin.
  Customize → Help layout opens Guided or Short list (compact) privately. My choices → Change something → Help still has layout and RPS invitations.
- BTD6 account opens a private form without first fetching a stored key. Viewing instructions and
  disconnecting require no provider lookup. Ninja Kiwi receives the key for a lookup. Remembering
  is optional. Migration 112 stores one text value per Discord account across servers with no
  application-layer encryption. Forget removes the live row. No promise about backups, old messages
  or provider revocation. Test with mocks only. Never inspect a stored key to check a connection.

## Boundaries for maintainers

The Help schema owns help.shortcuts (hidden and pins arrays of registry keys, empty by default),
help.rps_invites (allow by default), help.share_wallet (private) and help.home_look (guided).
All are per member and server. Balance lookups need the target's explicit sharing choice at open.
Payments show the amount without either remaining total. Other game results may disclose amounts.
The mutation pipeline audits changes, including preference history. Never use it to store keys.
The menu reads fresh state before writes under a single-worker lock. Before adding worker replicas,
move read-modify-write into a transactional storage operation. Challenge checks deny on storage failure.
Separate RPS and Deathmatch choices apply to new requests. A Deathmatch rematch is a new request. Existing matches continue.

The usage meter records personal.open, personal.save attempts and personal.menu commits. No selected
item, preference value, key or profile content belongs in these measures. Discord message redaction
and AI history filtering cover recognizable key text. They cannot recall posts or inspect images.

## QA observations and remaining work

On December 25 in qa-proof the first Help request around a deployment got no answer. A retry
showed six categories. Help → Find something → privacy → submit → Change my preferences → feature
picker → Leaderboard took roughly seven actions. There was no visible disconnect or invitations route
in the four settings categories. Games → Rock Paper Scissors explained free play and stakes clearly.
A direct free round took three actions and a tie printed the entire wallet. A second person's game
refused input but visually resembled the member's own game. Both wallets were visible in history.

Also check that shared navigation cannot reveal a private menu, a saved favorite cannot grant access,
a channel restriction does not erase a pin and a private match invitation reaches the opponent.
Keep real adventures intact. Use clean fixtures for first-run behavior, server policy, storage failure
and rapid presses. Do not equate desktop checks with a real phone test.

Next investigate inventory and remaining wallet surfaces across games, a replayable introduction, recovery
after an interrupted adventure, non-RPS invitations, accessible text for picture-only results and
data requests. No general export or deletion is promised. Check moderation retention before expanding
these controls.

## December 27 game panel delivery

A prefix command shares the invoking player's own game results, including progress, inventory and wallet, with the channel. Use /games or /help for private browsing. Sensitive settings, personal AI suggestions and checks on another player's sharing choices keep their own privacy rules.

For acceptance, send !help and choose Games. Visit Chicken Farm → Shop → Back → Games → Fishing → Games → Mining. Check the same public message ID throughout. Repeat privately from /games. A new command starts another journey. Invitations, separate confirmations and errors can have their own messages.

Use send_game_panel for direct prefix game builders and safe_edit for in-place navigation. private_destination governs staff delivery. privileged also covers player panels that need a visibility recheck.

## Release checks

- A rank card uses the Coins earned provider for the amount and position, including the
  image description. It never uses the current wallet. Hidden members can check XP publicly
  through !xpmenu. Recheck old rank selectors after changing visibility. Level
  announcements fail closed while role grants continue. XP & Levels offers quiet level-ups
  for both the channel announcement and the recent Spotlight and Leaderboard feeds. Roles can still imply a level.
- !inventory (including !mineinv) is self-only. Test another account, expired interactions, old Economy messages, Character and Help. A replaced view's timeout must leave its successor alone.
- My SuperBot opens with level, running adventures, coins to collect, collections and favorites (views/profile/home.py).
  Settings are behind My choices. The Guide replaced the Quick tour. What a member hides is not mentioned there.
  My adventures is offered while one is running. Check the original links
  without entering a lobby, resuming play, or taking a turn. Check the current channel
  permits Adventures. No new history store. Check both invitation choices independently.
- Public actions can still identify players, prizes, purchases, item names and achievements.
  A leaderboard opt-out does not make match participation anonymous. No retroactive recall.
  Next audit legacy shortcuts and world navigation, saved board images, notification and
  weekly delivery jobs, game-specific stats, pinned panels and message logs. Test on a phone.

## Remembered OAK recovery plan (design only)

Migration 112 and utils/db/btd6_player_keys.py currently hold a single value per user.
Keep btd6_profile_service as the only caller. Never use live values in a test or diagnostic.

1. Rehearse on synthetic rows. Provision a versioned encryption key outside Postgres with
   worker-only access and separately protected recovery custody. Verify restoration on
   a disposable clone. Keep the existing timeout and sanitized error reporting.
2. Add nullable version, nonce and ciphertext columns on the same row. Use a maintained
   authenticated encryption library, a fresh nonce per write and account ID, purpose and
   version as associated data. Constrain rows to one complete representation. Deploy
   compatible readers everywhere before enabling encrypted writes. A present but invalid
   encrypted record must never fall back to plaintext. Never log SQL arguments or keys.
3. Require explicit owner approval before any live conversion. In small restartable
   transactions lock each legacy row, verify a round trip, then atomically replace its
   representation. Skip changed or deleted rows. Disconnect deletes either representation.
   Test concurrent replace, forget, rollback, wrong account, damaged data and missing key.
4. Count formats and failures only. On failure pause conversion and roll back to the
   compatible reader, retain old key versions, and keep disconnect available. If recovery
   fails, ask for private re-entry. Reconcile deletions before restoring backups.
   Require a separate approval to retire legacy fields or keys after backup expiry.

## Follow-up to #2635

World and its worldcard / mystats shortcut follow prefix delivery. Retired shared mining controls
point to !minemenu. Fishing returns to the current panel. Shop confirmations show the cost only.
Catch runs once per command. Hidden opponents' records are checked again on every open.

Choosing a Deathmatch opponent or a creature trainer sends a channel invitation so the
opponent can respond. The selector says where it goes. The creature result leaves out
lifetime records and XP progress. Creature invitations use help.creature_invites
per server. Privacy & Data → Wallet, challenges & layout → Change a preference.
Refusal or unreadable preferences block the command, selector and rematch.
Existing invitations are unchanged. Direct commands can themselves mention a user.

## Recovery and alerts

My adventures uses the parent channel for a lobby and the play thread for a game.
Long histories retain active links first, then as many whole lines as fit.
XP & Levels → Change a preference controls public level-up notices. Quiet leaves
earning and standings alone. Weekly winners use filtered provider standings without
a self exception. After #2640 a retry checks
the channel binding and permissions again, rebuilds text and image, and keeps
the same claim and nonce. A send already accepted by Discord cannot be recalled.

Synthetic OAK design check on 25 December used disposable in-memory .NET AES-GCM
with a 12-byte nonce and 16-byte tag. A test message round-tripped. A different
account, purpose, version or modified ciphertext failed authentication. This tests
the design only. Before a migration, specify canonical associated-data encoding,
a key identifier distinct from format version and an atomic replacement condition.
Still rehearse concurrent forget, interrupted batches and backup restoration.

### Delegated task search

Help can list a specific task inside a staff panel when the actor holds its native permission. The role editing and self-role menu tasks use Manage Roles. The automation task remains under administrator visibility. The giveaway and event sign-up tasks follow their Manage Channels commands. A task checks the actual channel even from private Help. Opening it rechecks the action and returns a private actor-filtered panel. Discoverability never guarantees that SuperBot can edit a particular role. Check both hierarchies and bot permissions again when the target is known.

For a returning owner diagnosing channel access, start with the private report behind `!channelinfo <channel ID>`. A name may match several channels. Use the exact ID before comparing category sync, individual overrides and effective access. The request itself is public. Reopen after changes. The report never edits permissions.

## Showcase checks · 26 December 2026

Normal dropdowns replace the selected set on that menu. Select every interest you want to keep. Buttons and verification have different behavior. Refresh an older menu through Role Hub → Self-Roles, open the menu, Change, Save. Verify the original post as a member.

For mixed permissions compare the exact channel reports before relying on spam cleanup. A configured filter alone does not establish access. [Observed role changes, private fishing, signup privacy and channel checks](../audits/showcase-2026-12-26.md).
