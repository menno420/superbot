# Member experience and privacy

> **Status:** `reference` · 2026-12-25

## Starting points

- Shared Help stays general. **My SuperBot** opens a private response for the person who clicks.
  The prefix myprofile launcher is caller-bound. Use /myprofile again after a timeout.
- /profile is the member card others can see. /myprofile is personal. A hidden leaderboard or XP
  record suppresses public rank, level and title on the member card even when asking about yourself.
  Earlier posts are unchanged. Visibility is separate from opting out of earning rewards.
- My menu and customized /help show favorites, categories and games. All features and Find something
  ignore personal hiding while retaining current access checks. Direct commands remain available.
  Use Customize to hide, restore, pin, unpin or reset pins and hidden items. Hiding removes a pin.
  Guided or compact Help and RPS invitations are under Manage settings → Help.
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

## December 25 follow-up and release checks

- A rank card uses the Coins earned provider for the amount and position, including the
  image description. It never uses the current wallet. Hidden members can check XP in
  private through !xpmenu. Recheck old rank selectors after changing visibility. Level
  announcements fail closed while role grants continue. XP & Levels offers quiet level-ups
  for both the channel announcement and the recent Spotlight and Leaderboard feeds. Job details, gear,
  vault, recipes, skills, titles, fishing structures and loadout lists now open privately. Roles can still imply a level.
- !inventory (including !mineinv) is self-only. Test launcher reuse, another account,
  expired interactions, old Economy messages, Character and Help. A separate private message owns each private
  panel and its timeout. !treasury, !farm, !fishing, !minemenu and !character start privately.
- My SuperBot has a replayable Quick tour and My adventures. Check the original links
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

World and its worldcard / mystats shortcut open privately. Retired shared mining controls
point to !minemenu. A public cast returning to Fishing opens a separate private menu.
Shop confirmations show the cost only. Creature collections, catch receipts and battle
records open privately. Catch still runs once on command. Reopening its receipt never
catches again. Hidden opponents' records are checked again on every open.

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
