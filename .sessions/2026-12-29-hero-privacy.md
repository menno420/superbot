# 2026-12-29 — Keep wallet totals off Hero cards

> **Status:** `complete`
> **Run type:** manual

## Arc and checks

The coordinator saw a member’s wallet and item value from another account
after Games → Explore → Hero → My character on 32328d49. The character embed
read the same wallet used by the balance command. Its game panel is shared.
Choosing a hero must not automatically disclose wealth.

The shared character builder now skips both reads. It still shows level, gear,
location and deeds. The picture never included wallet data. Existing explicit
wallet and inventory requests keep their own audience rules. The two command
descriptions and corresponding website catalogue entries match the new card.

This connector draft includes #2835 c453e791 in full. Check combined CI,
including the character embed regression, before release. Repeat the two-account
journey with a fresh panel. Older Discord posts are not retroactively edited.
Confirm wallet lookup refusal from the other account. No live test by this author.

## Context delta

- **Needed but not pointed to:** the same card opens from a public game panel.
- **Pointed to but didn't need:** account changes and migration work.
- **Discovered by hand:** the prior unit test required public wealth totals.
- **Decisions made alone:** no financial fields on any character overview.
- **Flagged for maintainer:** inspect explicit mining inventory separately.
- **🛠 Friction → guard:** assert neither wallet nor mining inventory is queried.
- **📊 Model:** gpt-6

## 📤 Run report

- **Did:** removed implicit wealth disclosure · **Outcome:** coordinated draft
- **Shipped:** candidate on `codex/hero-privacy-29`
- **Run type:** manual
- **⚑ Owner decisions needed:** none
- **⚑ Owner manual steps:** none
- **⚑ Self-initiated:** none
- **↪ Next:** coordinator checks the new card from two accounts.
