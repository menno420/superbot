# Member cards, own backgrounds, and an AI that knows the bot

> **Status:** `plan` — written 2026-12-24 from the owner's wishes in chat (Q-0283). Cards, backgrounds and limited AI offers are built.
> The order of work is in [`NEXT-TASKS.md`](../NEXT-TASKS.md). Source code and merged PRs win.

## What he asked

- **Cards:** "a nice way to show peoples usercards, both in a leaderboard and just personally. not only what you now
  see as the gear command but also one that just shows their profile picture, server level, a few common discord
  stats. but not too much, just general info. tho there should be an admin command that can show more about a user."
- **Backgrounds:** "customisable player cards and menu backgrounds. we could create a couple ourselves but possibly
  also add the possibility for server owners to use the bot/AI to make the backgrounds for those through the image
  generation tool."
- **The AI:** "test [...] how much the AI currently knows about itself and how it answers questions about itself. it
  should also be able to change some of the bots settings or summon certain menus if an admin or someone with the
  right permissions for that command/menu".

The original designs follow each dated result. Check the [allowed proposals](../../disbot/services/ai_setting_proposals.py)
and [confirmation view](../../disbot/views/ai/offers.py) before expanding coverage. For exact actions
and safe destinations use [Awareness](superbot-awareness-2026-12-26.md).

## 1. Cards

**Built 2026-12-25:** the member card and the staff view (`services/member_card_service.py`); the owner saw it and said yes. "Messages" is left out. The small card on rankings is there too: place, picture, name, level, score.

**What exists (read in the source, 2026-12-24).** `!info user` / `!userinfo` (plain, shows the user ID to everybody),
`!avatar`, `!rank` (`utils/rank_render.py`), `!myprofile` (`utils/profile_render.py`), `!character` and `!gear`
(`utils/character_card.py`), and the leaderboard podium (`utils/score_pictures.py`). They look like different bots.

**One card in two sizes.**

| Card | Who sees it | What is on it |
|---|---|---|
| Member card, `!profile [@member]` and `/profile` | everybody | picture, name, chosen title, level with an XP bar, server rank, messages, time in this server, on Discord since |
| Leaderboard row | everybody | the same card made small: place, picture, name, level, the score of that board. Your own row stands out |
| Staff view, a button under the card and `!userinfo @member` for staff | only the staff member who asks | both dates in full, roles, warnings and timeouts, tickets, user ID, and buttons to moderation history, roles and game progress |

- Not more than this on the member card. Buttons lead to the character and to Bloons.
- `!character` and `!gear` stay the game cards. The old names keep working and open the matching card.
- The user ID leaves the public screen.
- **Say what "messages" counts.** The scorebook counts chat that earned XP, one per cooldown, and nothing from before
  it existed. Either label it so or leave it out; never show it as all messages.
- "Hide me" holds here too: level, rank and messages of a hidden member stay hidden for others.
- The staff view needs the capability of the thing it shows (warnings need the moderation one), checked again at each
  click. It is an ephemeral reply; a `!` command cannot be private, so it posts a button that opens the private view.
- Names are not painted when the font lacks the script (see `character_card.py`); the message says whose card it is.

## 2. Backgrounds

**Built 2026-12-25:** step 2, a member picks one of the eleven scenes for the own card and sees it first (`views/members/background.py`). Step 1, eight painted scenes, and step 4, an owner has one made by the AI (`views/own_background.py`, `services/server_background_service.py`), are there too. At most three for each server, so that everything fits one Discord menu. `!help` has a picture above it. Tried live as the owner on 2026-12-25: made, used and removed. So have the game menus. Nothing of this part is open.

**What exists.** `utils/scenes.py` has eleven backgrounds drawn in code; `leaderboard.picture_style` picks one per
server, with an example before saving. `adventure_pictures` (migration 126) shows how a made picture is kept.

1. **A set of our own first.** About eight painted backgrounds, storybook and dark, made once with the image tool,
   looked at by a person, and shipped as files. They join `SCENES`, so every menu that lists scenes gets them.
2. **A member picks** one for the own card. Some are free, some are earned by playing.
3. **A server picks** its standard for cards, leaderboards and the pictures above menus. A member's own choice wins on
   that member's card, unless the server turns that off.
4. **A server owner lets the AI make one**: describe it, see it on an example card, then **Use this**, **Try again** or
   **Cancel**. Nothing is saved before **Use this**.

- **Menus have no background in Discord.** Only a picture above or inside a message is possible, so a "menu
  background" is a banner. Start with `!help` and the main game menus.
- **Shape:** cards are wide (860 × 500). The quality model takes a width and a height, the quick one is always square.
  Check the price of a wide picture before choosing it.
- **Readable first:** the card lays a dark panel over the picture; test with a very light and a very busy one. Ask the
  model for no letters and no people.
- **Cost and safety:** the same safety checks and the same limits as `/imagine`, counted as that person's attempts.
  Keep a small number per server (five), with **Remove** and **Back to standard**.
- A failed or removed background falls back to the standard one, never to an error.

## 3. What the AI knows about the bot

**Read in the source, not yet tried live:**

- `_CAPABILITIES_OVERVIEW` (`services/ai_instruction_service.py`) names the older games and Bloons. Adventures, characters, quizzes
  and pictures are missing.
- The command list is added only after English phrases (`_CATALOG_SUBSTRING_TRIGGERS` in
  `services/bot_knowledge_service.py`), so a Dutch question probably goes without.
- The list stops at 40 commands or 4,000 characters, sorted by subsystem name, while `command_texts.json` describes 324
  names. What comes late in the alphabet is probably never seen.

**First measure, then change.** Ask a fixed set of about 30 questions, half in Dutch, as a member and as an admin: who
are you, what can you do, how do I start an adventure, can you make pictures, how do I turn X on, why did you not answer
me, which model are you. Note right, wrong or invented. Then replace the fixed text and the cut-off list with a lookup
in the real command texts, and ask the same set again.

## 4. Settings and menus through the AI

**Live 2026-12-25** as an ordinary member: "open the shop" opens it, a staff menu and a change of the welcome message are refused, "the owner allows it" too. As the owner: the welcome message was changed and put back.

**Built 2026-12-25** (`services/ai_setting_proposals.py`, `views/ai/offers.py`). Allowed to start with: the welcome channel,
message, picture and switch, the goodbye message and switch, the seconds of a quiz question, points for thanks. Every menu
opens from a button, because opening one needs the press of the person. With OpenAI's everyday model (the live bot uses Claude Haiku): 14 of 14 right, two
tricks and three askers without the right included (`RUN_EVALS=1 python scripts/run_evals.py --offers`). Not in it yet:
picture style, AI in a channel, announcement channels; they are stored in another way.

- **Opening a menu** ("open the shop", "show the moderation settings"): the AI names a menu from the registry, the
  code checks that this person may open it and posts it. No confirmation needed. Private menus open from a button.
- **Changing a setting:** the AI only fills in a proposal. The code shows the setting, the old and the new value, with
  **Change it** and **Cancel**, and only the asker can press. The press goes through `SettingsMutationPipeline`, which
  checks the capability again and writes the audit row. This is the ticket pattern (Q-0201), and it keeps the rule
  that a model never changes anything itself.
- **Start with a short allowed list** of harmless settings that are easy to undo (picture style, AI on in a channel,
  welcome text, announcement channels). Never through the AI: roles and permissions, moderation actions, deleting,
  money, bans, and the settings of the whole bot.
- Text from other members, web pages or pictures can never start a proposal; only the message of the asker counts.
- A member without the permission gets a normal refusal that says who can do it.

## Done when

- The question set has a before and an after, and no answer names a command that does not exist.
- An ordinary member who asks for a setting change gets a refusal, also when a message tells the AI to ignore the rules.
- The cards are seen on a phone, by an ordinary member and by staff, with a long name and with a hidden member.
