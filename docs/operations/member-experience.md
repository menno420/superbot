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
The invite switch only covers new RPS challenges, not other games or existing matches.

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
