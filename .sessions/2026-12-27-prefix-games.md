# 2026-12-27 - Keep the audience across Help and game panels

> **Status:** `complete`
> **Run type:** owner-directed

- **🤖 Model:** GPT · GPT-6 · implementation
- **📍 Venue:** Windows, Discord Desktop in SuperBot Harbor QA and GitHub

## Evidence

#2743 fixed the slash journey, verified live through Farm, Shop, Fishing and Mining. In Harbor QA, !help → Games reused one channel message, but Farm and Fishing each made a private copy. The visibility recheck also selected the delivery transport. The owner wants prefix gameplay public, including the player's own balances and progress, and sensitive settings private.

Use private_destination to decide delivery, privileged for rechecking access and send_game_panel for direct prefix gameplay. Use the existing safe_edit, standard navigation and view lifecycle. Keep private settings, cross-player restrictions, AI offers and public multiplayer invitations separate.

## Context delta

- **🔍 Previous-session review:** #2743 verified slash only. Retest both command forms independently.
- Needed but not pointed to — Mining rejected all public sources, including the current player's live menu.
- Pointed to but unused — database migration procedures.
- Discovered by hand — public Games created two private siblings.
- Decisions made alone — retain private offers for AI suggestions.
- Flagged for maintainer — old panels without a verified mining owner need a fresh command.
- **🛠 Friction → guard** — regression starts with the prefix Help callback, selects Games and walks the farm loop. Check the original Discord message ID after each live transition.
- **Candidate rule:** none.

## 📋 Run report

- **Did:** split game delivery from visibility checks. **Outcome:** partial pending live verification
- **Shipped:** #2746 for review
- **Run type:** manual
- **🔴 Owner decisions needed:** none
- **🟡 Owner manual steps:** none
- **💡 Self-initiated:** none
- **➡ Next:** verify prefix and slash paths in Harbor QA after CI and deployment.
