# SuperBot — bot changelog

> **Status:** `living-ledger` — the **curated, user-facing** "what's new in the bot"
> source. One entry per *user-visible* bot change (a new command, a new game, a fix a
> user can feel). The public bot site renders this at `/changelog`
> (`scripts/export_dashboard_data.py` parses it into `site.json.bot_changelog`).
> Decided in router **Q-0179** / plan §7.5 (2026-06-19): a curated file, **not**
> auto-derived from session logs — the run-type seam classifies *how a session ran*,
> not whether a change is user-relevant, so auto-deriving would leak dev-internal noise
> onto a user surface.

## What belongs here (and what does not)

- **Belongs:** a new command or game; a visible new feature; a behaviour or bugfix a
  user would notice; a meaningful UX change. Write it in **user language** — "you can
  now…", not "refactored the X service".
- **Does not belong:** internal refactors, docs/tooling/workflow changes, CI work,
  test-only changes, routine reconciliation passes. Those live in the dev site's
  `/updates` feed (the `.sessions/` logs), never here.

## Format (parsed — keep it stable)

One list for the bot and the website (Q-0286). Newest first. An entry looks like this:

```text
## YYYY-MM-DD — A title in plain words (feature)

> For everyone · bot, website · quiz, leaderboard

What a person notices, in one paragraph.

- More, when there is more to say.
```

- **Kind**, behind the title: `(feature)`, `(improvement)` or `(fix)`.
- **Who**, first on the line under it: `For everyone` or `For staff`. Without it an entry is for staff.
- **Where**: `bot`, `website` or both. The control panel is `website`.
- **Which features**: their keys in `disbot/data/json/feature_cards.json`. The name and the Trial label come from there,
  so do not type a stage here. A test checks the line of every entry since December 2026; older ones may lack it.

The website shows everything, with a mark on what is for staff. `/whatsnew` and the news in a channel show the same list;
members only get what is for everyone, and news about only the website goes to staff when it is for staff.
After a change run `scripts/export_dashboard_data.py`.

> **Seeding note (2026-06-19).** This file is **seeded** as part of the website
> two-site split foundation (plan §5, unit S1). The entries below are an initial,
> deliberately small set so `/changelog` renders something honest on day one; the
> ongoing discipline is to add one entry here whenever a *user-visible* change ships.

---

## 2026-12-29 — Make your own quiz (feature)

> For everyone · bot · quiz

Where staff turn it on, you can write a quiz of your own with **Make a quiz** in `/quiz`. Staff read it, and after
their yes it can be played in that server.

- One form holds a question, the right answer and three wrong ones. A quiz has 3 to 20 questions.
- Staff choose the channels and approve each quiz under `/quizadmin` → **Community quizzes**. A changed quiz goes
  back to them.
- Community quizzes give no leaderboard points or XP.

## 2026-12-28 — Make role menus on the website (feature)

> For staff · website · role

The control panel has a page for menus where members pick their own roles. The menu stands next to your choices and changes while
you type.

- Start from a ready-made menu, or empty. Use roles you have, or make new ones with a name and a colour.
- Change, copy, post again or delete the menus you have, also those made in Discord.
- Try it without an account in the demo server.

## 2026-12-28 — The picture filter checks forwarded pictures too (fix)

> For everyone · bot · image_moderation

Where a server has the picture filter on, a picture in a forwarded message is now checked like one you upload. That means it is sent to
OpenAI to be checked, as uploaded pictures already were. Nothing changes where the filter is off.

## 2026-12-28 — The filters read forwarded messages too (fix)

> For everyone · bot · automod, cleanup

Forwarding a message was a way around the filters. If a server blocks certain words, invite links or messages in capitals, a forwarded
message now follows the same rules as one you type.

- Nothing to set up: each server's own choices count, also per channel.
- Staff can find old forwards with `!cleanuphistory`.

## 2026-12-28 — See your role menu while you make it (improvement)

> For staff · bot · role

`!rolemenu` now shows the menu exactly as members will see it, in every step. Choose what it is for, such as name colours, games or
notifications, and suitable roles are filled in.

- Everything happens in one message. No loose messages underneath.
- New roles are only made when you post, and the button says how many.
- Roles you added stay when you add more.
- A role with staff rights needs an extra yes.
- "Autoroles" now finds these menus too.
## 2026-12-28 — Start with a ready-made list of blocked words (feature)

> For staff · bot, website · automod, cleanup

You no longer have to type every word yourself. Pick a ready-made list: swearing in English, Dutch or German, slurs, sexual words, or
gift scams. You can look at all words first and change them. The list is then your own, and stays off until you switch it on. You find them
on the filters page under "Your own lists" and in `!automod` under "New word list".

## 2026-12-28 — Make your own lists of blocked words (feature)

> For staff · bot, website · automod, cleanup

Next to Blocked words you can now make lists of your own, such as "Swearing" or "Spoilers". Each list has its own channels and does
its own thing: remove, remove and warn, or only tell staff. A new list is off and never warns until you say so. Put in one letter and
every message with that letter goes, only in the channels you pick. You find them on the filters page and in `!automod`.

## 2026-12-28 — Uwulock is now called speechlock (improvement)

> For everyone · bot, website · uwulock

It has four ways of talking now, so the old name no longer fitted. Staff use `/speechlock add` or right-click someone, Apps, Speechlock.
`!uwulock` keeps working, and settings and locks stay as they were.

## 2026-12-28 — A picture that fails says more (improvement)

> For everyone · bot · ai

Sometimes the picture maker does not take a description, even a harmless one. The bot now says so and asks for other words, instead of
saying that pictures are unavailable.

## 2026-12-27 — A new speaking style: Pig Latin (feature)

> For everyone · bot, website · uwulock

Staff can now lock someone into Pig Latin: "Hello everyone" becomes "Ellohay everyoneway". Try it for yourself with the private
preview in `!uwulock`.

- Links, names, numbers and words like "not" and "don't" stay as they are, so people still understand each other.

## 2026-12-27 — Clearing old messages finds disguised words too (improvement)

> For staff · bot · cleanup

`!cleanuphistory` with your blocked words now also finds spellings like "b4d" or "b a d", when your word filter reads those too.
Until now it only found the word as you typed it. Long word lists are also much faster.

## 2026-12-27 — The history page opens on every server, and Undo is more careful (fix)

> For staff · website · settings, automod, ai

The history page did not open for servers that already had older changes. Now it does, with those changes in the list.

- If something was changed again since, the page names the person who changed that same thing.
- A text or list that was made empty can be put back at once, without a question about a change nobody made.
- An undo on the website does not switch protection off for one channel.

## 2026-12-27 — History: see who changed what, and put it back (feature)

> For staff · website · settings, automod, ai

The control panel has a page with the history of your server: who changed what, when, and what it was before. **Undo** puts one change back.

- Changes made in Discord are there too.
- If somebody changed the same thing again since, the page says so and asks first.
- An undo is in the list as well, so you can undo that.
- Settings go back as far as the bot has them. Choices for a channel, blocked words and where the AI answers are kept from now on.
- Your staff log now also says when somebody changes where the AI answers.

## 2026-12-27 — Every channel its own filter rules (feature)

> For staff · bot, website · automod, cleanup

A filter used to do the same in the whole server. Now a channel or a category can have its own action and its own numbers: ten quick messages are fine in a chat about memes, while three are too many somewhere else.

- On the filters page choose a channel, and under a filter **Change what happens here**. In `!automod` choose a channel and a filter.
- Until you choose something, a channel stays the same as the server.
- Write your own line for a member whose message was removed, for each filter, or switch that line off.

## 2026-12-27 — A staff log you can read (improvement)

> For staff · bot · logging, moderation, automod

The cards in your staff log were written for the people who build the bot. Now they say in plain words what happened, where, and who did it.

- Every kind of card has its own color: removed messages are orange, warnings and punishments red, lifted ones green, settings blue, roles and channels purple.
- A changed setting shows what it was and what it is now, with the same names as on the website.
- `!automod` can do more. Choose a filter to change what it does and its numbers. **Leave staff alone** is there too.
- The filter for messages in capitals is called Caps everywhere.
- Choices you made for a channel go away when you delete that channel.

## 2026-12-27 — Help from the owner of the bot shows in your log (improvement)

> For staff · bot, website · settings

The owner of SuperBot can help you set the bot up, in a server they are a member of. They could do that in Discord already; now it works on the website too. Every change they make there gets a line in your log for staff, if you have one, so you can see it and change it back.

## 2026-12-27 — Let people share the link to your own server (feature)

> For staff · bot, website · automod

The invite filter removed every invite link, also one to your own server. Now you can allow those: for one channel, a category or the whole server. Links to other servers are still removed there. Look for **Links to this server** on the filters page, or in `!automod`. Nothing changes until you allow it.

## 2026-12-27 — A clearer website and control panel (improvement)

> For staff · website · settings, automod, ai, moderation, help

A walk through the whole site as a visitor showed what was unclear, and that is fixed.

- Searching the control panel for "blocked word" now finds the filters.
- The setup step about your staff also lets you choose what happens after too many warnings.
- The AI setting says "The bot's usual choice" when nobody chose, and names the others in plain words.
- Games that are still a trial say so on the Games page too.
- Old addresses, such as /commands, lead to the pages of today.

## 2026-12-27 — Filter or allow, instead of on or off (improvement)

> For staff · bot, website · automod, image_moderation, cleanup

For one channel or category, the filter buttons now say what happens to the messages: **Filter**, **Allow** or **Same as server**. "On" was easy to read as "links are allowed", while it meant that the filter was on. `!automod` uses the same words. Only the words changed; every choice you made stays.

## 2026-12-27 — No warning for a message that is still there (fix)

> For staff · bot, website · automod, image_moderation

When the bot was not allowed to remove a message, the member still got a warning, and three warnings give a timeout. Now nobody is warned for a message that stays. The filters page is also more exact: every Discord invite link counts, also one to your own server; messages with fewer than 10 letters never count as caps; and the seconds under Spam count for two other filters too.

## 2026-12-27 — Quick messages in one channel are no longer "spam across channels" (fix)

> For staff · bot · automod

The filter for spam across channels also counted messages that were all in the same channel. So it could remove a quick chat, with the wrong reason. Now it only acts when somebody writes in two or more channels. A burst in one channel is up to the spam filter. The staff log also says in which channel a message was removed.

## 2026-12-27 — Automatic filters, with your own choice per channel (feature)

> For staff · bot, website · automod, image_moderation, cleanup

All automatic filters are on one page now: spam, invite links, repeated messages, mass pings, capitals, blocked words and pictures. Choose for the whole server, and switch one filter on or off for one channel or category. The nearest choice counts, and a thread follows its channel. In Discord, `!automod` shows and changes the same.

- Choose what each filter does: remove and warn, remove only, or only tell staff.
- An edited message is looked at again, so a link can not be edited in.
- A member sees for a few seconds why a message was removed.
- Staff can be left alone. That is on for servers that start using the filters now; it changed nothing for others.
- A thread in a channel the filters skip is skipped too.

## 2026-12-27 — One switch for every feature (improvement)

> For staff · website · settings

On the control panel every feature is now in one list, with one switch and its settings underneath. Before, some had two switches that could disagree, and one of them only hid the commands. When something is on but still misses a channel, it says so and **Fix it** takes you there. Nothing was switched on or off by this.

## 2026-12-27 — The AI only sends you to commands you can use (improvement)

> For everyone · bot · ai, moderation, role

Ask the AI how to do something, and for moderation, roles and fishing it now checks your own permissions and the channel first. Somebody who may ban but is not an administrator hears about the ban command. Somebody who may not hears that it is for staff.

## 2026-12-27 — A start for new members (feature)

> For staff · bot · welcome

You can welcome newcomers with one button, **Begin your adventure**. They choose a character, which only they can see, and get a role that opens the channels you picked. Set it up with `!startsetup`, or from `!welcome`: a preview shows every change first, and one button puts everything back. It is off until you confirm.

## 2026-12-27 — The control panel is open (feature)

> For staff · website · settings

You can now log in to the control panel with Discord and change your own server's settings on the website. It shows the servers where you are an administrator. A change on the website shows in Discord right away, and the other way round. SuperBot checks your rights itself with every change, so somebody who is no longer an administrator can't change anything.

## 2026-12-26 — News you can filter, and read in full (improvement)

> For everyone · bot, website · utility

What's new is one list for the bot and the website. On the website you can choose which of the two you want to see, news for staff is marked, and every item leads to the feature it is about.

- Longer news used to stop after the first paragraph, here and in /whatsnew. Now you get all of it.
- The page of a feature shows its latest news.

## 2026-12-26 — One name for every feature, and honest about trials (improvement)

> For everyone · bot, website · help, settings

Every feature now has the same name in Discord, on the website and in the control panel. Karma is called Thank-you points, Deathmatch is Duels, and Automod is Automatic filters. All commands still work, and searching for the old name still finds it. A feature that works but is not proven yet says Trial, and the website tells you why. Nothing was switched on or off.

## 2026-12-26 — Setup tells you what it checked, and what the AI sees (improvement)

> For staff · bot · settings, ai

In the advanced setup, Can this work? now checks every change you prepared: is the channel still there, may SuperBot post in it, can only staff read the log. It says what will not work and what it could not check, and only calls it fine when everything was checked. With /setup-describe you first see exactly what would go to the AI. Channels are only named when you pick them, and hidden channels never are. Suggestions by channel name now find your welcome channel, and leave out channels SuperBot can't use. When it has no suggestion it says so, and what you can do next.

## 2026-12-26 — A portrait for your card, from level 5 (feature)

> For everyone · bot · utility

From level 5 the AI can draw a character you made up for your SuperBot card. Press Portrait under your own /profile, describe someone, and only you see it until you use it. No real people and no characters from films or games. It is a trial, works where the server has the AI on, and server admins can switch it off.

## 2026-12-26 — My SuperBot is about you (improvement)

> For everyone · bot · utility

/myprofile now opens with your level, the adventures you can continue, coins that are ready, your fish and creatures, and your favorites. Your settings are one press further, under My choices. Only you see this page, and what you hide from your menus stays away here too.

## 2026-12-26 — A guide and handy commands (feature)

> For everyone · bot · help

Type /guide to read how the bot works, one page at a time: levels, coins, games and getting help. It also has a list of handy commands that Help does not show. Staff get a guide of their own, from the first set-up to when something does not work. Asking Help "how does the bot work" finds it too.

## 2026-12-26 — See what is new in SuperBot (feature)

> For everyone · bot · utility

Type /whatsnew to read what changed. Server admins can also have it posted in a channel, for everyone or for staff only.

## 2026-12-26 — Check your server at a glance (feature)

> For staff · bot · settings

Check my setup is now a card: what you set up, what really works, and in which channels SuperBot can remove spam. It names the first thing to fix and has a button that takes you there.

## 2026-12-26 — See what setup will change before it does (improvement)

> For staff · bot · settings

The advanced setup now shows every change in plain words: how it is now, how it will be and why. Look at them one by one, leave some out, and only then apply.

## 2026-12-26 — Setup applies exactly what you checked (fix)

> For staff · bot · settings

A change someone adds while you are checking your setup is no longer lost, and trying again repeats only what failed.

## 2026-12-25 — Plan your posts with /posts (feature)

> For staff · bot · utility

Administrators can prepare messages that SuperBot sends at a time they choose: every day, on chosen days, once on a date, or every few hours. Posts do not go out yet; the page says so until this is switched on for SuperBot.

## 2026-12-25 — Setup, the AI and the control panel stop surprising you (fix)

> For staff · bot, website · settings, ai, xp

Pressing a setup button twice no longer makes channels or roles twice, and a setup with every question answered now counts as finished.

- A new server gets **All steps** as the highlighted setup button. Choosing the kind of server only fills in what you never chose: it no longer switches off a filter you had on.
- In Command access, **Selected channels** needs a channel first, and the menu shows the channels you already chose.
- XP and time rewards only offer roles the bot can give.
- When the AI can't answer, you see a sign under your message: ⚠️ no answer, 🔒 your level is too low, ⏳ too soon. It also says when it can't open a video or file.
- `!ai forget` really forgets, also when the AI may read older messages. The Behavior page has its menu again.
- On the website you can put changes to the Help menu back, every field says what it takes, and a channel the bot can't write in is listed under "Needs your attention".

## 2026-12-25 — Bloons: clearer answers, readable leaderboards (fix)

> For everyone · bot · btd6

Bloons answers no longer end in a block of code-like text, race leaderboards show times and boss leaderboards show tier, cash and time. You can send in and read strategies from the !btd6 menu, rejected strategies are gone from the lists, and every command named on a Bloons screen now works.

## 2026-12-25 — Moderation, tickets and logs you can trust (fix)

> For staff · bot · moderation, cleanup, ticket, logging

A banned word can no longer slip through behind a `!` or a command, and adding `*` as a banned word is refused. The server owner can always moderate, also without a role. SuperBot now only says it deleted, kicked, timed out or slowed something down when that really happened. Pressing twice no longer opens two tickets, long tickets keep their end, and a ticket channel stays when its conversation could not be saved. `!logging` is written in plain words, has a button to turn logging on, and no longer offers logs that stay empty.

## 2026-12-25 — Safer bets and a full inventory (fix)

> For everyone · bot · blackjack, rps_tournament, inventory

Two blackjack or Rock Paper Scissors bets in the same channel can no longer make coins disappear. The inventory opens again when you own every kind of item, the buttons of a finished game leave your next game alone, and the vault shows what an upgrade costs before you press.

## 2026-12-25 — Check your stats anywhere, moderate anywhere (improvement)

> For everyone · bot · help

Slash commands that only you can see, such as /games, /quiz, /economy and /karma, now also work in channels where commands are off. Staff commands work in every channel.

## 2026-12-25 — Set up your server on the website (feature)

> For staff · website · settings, logging

The control panel now walks you through welcome, staff, spam and a log, one step at a time. You can also choose there where the log, level-ups and prizes go.

## 2026-12-25 — Give every channel its own purpose (feature)

> For staff · website · channel

Server administrators can choose on the website what works in each channel, with ready-made types such as Mine, Arena and Chat only.

## 2026-12-25 — Giveaways with requirements and tickets (feature)

> For everyone · bot · proof_channel

Staff can now choose who may enter a giveaway (roles, level, days in the server, a score such as creature battles won) and give loyal members more tickets. **Start a giveaway** in `!giveaway` shows a preview first. Members press **My chances** to see what they still need, how many tickets they have and why. Without changes, everybody has the same chance, as before.

## 2026-12-24 — The AI tells your adventure (feature)

> For everyone · bot · adventure, ai

In a server where AI is on, the AI tells every turn of `!adventure` in its own words. Press **Say what you do** to type your action, and **Invent a story** to have a new story written, about anything you like. The dice, the damage and the rules stay the game's own. Staff can turn it off under `!settings`, Adventures.

## 2026-12-24 — A new story for mixed teams (feature)

> For everyone · bot · adventure

The Sleeping Mountain is a second adventure. In some scenes everybody does a different task at the same time, so a team with different heroes gets much further than four of the same. Some enemies heal or have hard scales until you find the right way to hit them. For who has learned many skills there is a new level: Legend.

## 2026-12-24 — Skill trees (feature)

> For everyone · bot · adventure, deathmatch

There is now a skill tree for each of your six stats, with 36 skills to learn. Every skill helps you in a small game and in fights. Learn twelve new special moves, like Drain, Poison blade and Coin toss, and take three of them into adventures and duels with your own gear. You get points by levelling up your stats and your game level. The points you spent before came back, so start with `!skills`.

## 2026-12-24 — Duels and adventures fight by the same rules (feature)

> For everyone · bot · deathmatch, adventure

In a duel you both choose a move in secret, and then you see what happens. Attack beats Trick, Trick gets past Defend, and Defend holds an Attack and hits back. Every character also has a special move. In an equal duel everybody is just as strong, and only those count for the leaderboard. You can also fight with your own gear: better gear helps, but you can now win against it. Enemies in adventures have weak spots, and show when they raise their guard.

## 2026-12-24 — Choose your character (feature)

> For everyone · bot · adventure

You can now be a Warrior, Scout, Mage, Healer or Wanderer, each with its own look. Six stats grow with what you play: mining trains Strength, fishing Agility, quizzes Wits. What you trained helps you in adventures and duels. Start with `!characters`; the first choice is free.

## 2026-12-24 — A new card for your character and gear (improvement)

> For everyone · bot · adventure

`!character` and `!gear` now show your character, stats and unspent skill points in one picture.

## 2026-12-24 — All skill points count (fix)

> For everyone · bot · mining

Points in Mining, Fortune and Crafting now really give you more ore, rarer finds and more loot.

## 2026-12-24 — Fair dice for everything (feature)

> For everyone · bot · general

You can now roll any dice with `!roll d20`, `!roll 2d6+3` or `!roll 10-20`, flip a coin with `!flip`, choose with `!pick` and make random teams with `!teams`. Ask the AI for a roll and it uses the same dice.

## 2026-12-24 — Combat points count in duels (fix)

> For everyone · bot · deathmatch

Skill points in Combat now really give you extra damage and health in a Deathmatch.

## 2026-12-24 — Adventures (feature)

> For everyone · bot · adventure

Type `!adventure` or `/adventure` and play a story with up to four people, or alone. You pick a hero, choose together what happens, and the dice decide whether it works. What you do early changes what you can do later. In a fight, look at what the enemy is doing: attacking is not always best. Play it together in one evening, or choose **Take your time** and give everybody a day per turn. The first story is **The Lost City of Aethermoor**, with four endings.

## 2026-12-23 — Old menus stay away (fix)

> For everyone · bot · games

When you opened a game from a menu, the greyed-out buttons of that menu could come back a few minutes later, in the middle of your game. That no longer happens, in any menu of the bot. In endless duels the big hit now comes at least every fourth turn, so Defend always matters.

## 2026-12-23 — Trivia for everybody, and endless duels (feature)

> For everyone · bot · quiz, deathmatch

`!trivia` now asks the whole channel a question with four answers. Everybody has one try, and the first right answer gets quiz points. You can pick a topic too, like `!trivia norse`. And in `!deathmatch` there is a new **Endless run**: beat the bot again and again until your lives are gone. Watch out when the bot winds up for a big hit, because Defend blocks it. Choose Easy, Normal or Hard; your record goes on a new leaderboard.

## 2026-12-23 — Endless runs in the quiz (feature)

> For everyone · bot · quiz

How far do you get? In an **Endless run** you answer every question of a topic, and then go on with a random other one, until your lives are gone. Easy gives you three lives, Normal and Hard two. On Hard the next question comes after five seconds, ready or not. Finish a whole topic and you get a life and your helps back. The bot keeps your record per level, and there is a new leaderboard for it. Endless run replaces the old Survival mode.

## 2026-12-23 — Easy, Normal and Hard in the quiz (feature)

> For everyone · bot · quiz

Pick your level when you start a quiz. **Easy** gives more time and help on every question, **Normal** gives three helps per quiz, and **Hard** is fast and has no help. Help means removing a wrong answer, or seeing the English names. A right answer is worth 1, 2 or 3 points on the leaderboard, and the bot remembers your level. Did you do well? Then you can go straight to the next level. Made mistakes? Press **Practise my mistakes**. There are 25 new easy questions about Norse mythology too.

## 2026-12-23 — Original and English names in the Norse quiz (feature)

> For everyone · bot · quiz

The Norse questions now write all names the original way, such as Óðinn and Víðarr. Do you only know the English ones? Press **English names** under the question. Alone, the names change on the spot; in a quiz with others you get your own private copy. After each answer you see both names.

## 2026-12-23 — Winners of the week, and /leaderboard (feature)

> For everyone · bot · leaderboard

SuperBot can now post the winners of the week every Monday: who was first in messages, fishing, the quiz and all other rankings, and who did best overall. Server admins turn it on by choosing a channel with **Weekly winners** under a leaderboard, and can look at an example first. Leaderboards also open with `/leaderboard` now, where you pick the ranking and the period from a list.

## 2026-12-23 — Backgrounds for quizzes and rankings (feature)

> For everyone · bot · quiz, leaderboard

Every quiz topic now has its own background, such as northern lights for Norse mythology and balloons for Bloons TD 6. The picture shows how far you are and your score, and you get a result picture at the end. Leaderboards show a podium with profile pictures and your own row. Server admins can pick one look for the whole server, or turn pictures off, with the **Style** button under `!leaderboard`.

## 2026-12-23 — New leaderboards (feature)

> For everyone · bot · leaderboard

`!leaderboard` now shows who leads this week, this month and of all time. There are new boards for messages, jobs, the quiz and creature battles, and you can pick one fish, one ore, one job or one quiz topic. You always see your own place and how far the next one is. Mining now ranks the ore you dug up, so selling no longer costs you your place. Weeks and months start counting today.

## 2026-12-23 — Hide me works (fix)

> For everyone · bot · leaderboard

Hiding yourself from the leaderboards did nothing. Now it does, on every board and in `!rank`, and there is a **Hide me** button under the leaderboard. Your scores keep counting.

## 2026-12-23 — Plan a quiz, and knockout (feature)

> For staff · bot · quiz

Staff can plan a quiz for the whole channel in `!quizadmin`: it starts after the time you choose, once or again and again, for example every day. There is also a new way to play together: Knockout, where one wrong answer puts you out and the last one left wins.

## 2026-12-23 — Play a quiz (feature)

> For everyone · bot · quiz

Type `!quiz` or `/quiz` and pick a topic: general knowledge, Norse mythology, Bloons TD 6 or Limbus Company. Play alone, challenge a friend, or play with the whole channel. There are six ways to play, from a quiet practice round to a race to five points, and a leaderboard. The Bloons questions come from the current game data. Staff choose the topics with `!quizadmin`.

## 2026-12-23 — Help in plain words (improvement)

> For everyone · bot, website · help

`!help` now says in plain words what a command does, the same as this website. `!help` with the name of a command also shows its options and an example where that helps. The menu you get when you type `/` uses the same texts, and tells what to fill in. `!help ban` and 47 other commands used to answer that the command does not exist; that is fixed.

## 2026-12-23 — Many more Bloons answers (feature)

> For everyone · bot · btd6

Ask what a Banana Farm earns, how much money you get from one round to another, which rounds have a certain Bloon, what a paragon costs, or how many pops and how much cash a degree takes. The bot now answers these straight from the game data. It used to refuse some of them, and got a few wrong.

## 2026-12-23 — The bot knows what you reply to (fix)

> For everyone · bot · ai

Press Reply on an answer and ask further, like "and for the ninja?". The bot now sees which message you mean, and remembers its own ready-made answers too.

## 2026-12-23 — More is ready from the start (improvement)

> For staff · bot · welcome, proof_channel, counters, logging

Greetings, giveaways and member counts no longer have to be switched on first. In a server the bot joins from now on, goodbyes and logs are ready too. Nothing is posted until you have picked a channel. Spam filters and AI answers stay off until you switch them on.

## 2026-12-23 — Sign-ups for events (feature)

> For everyone · bot · event_signup

Staff can now post a message with buttons to see who joins an event, with `/signup` or `!signup`. Everybody sees how many people gave each answer; only the organiser and staff see the names. For a Bloons TD 6 Social Season the answers are ready-made, and the message shows how much of the event your team can expect to finish. For any other event you write your own answers.

## 2026-12-22 — The AI remembers 10 messages (fix)

> For everyone · bot · ai

In a longer conversation the AI could think that you had said what it had said itself. That happens less now: it keeps its own answers and yours apart, and remembers the last 10 messages of a channel instead of 3, so you can come back to something from a few questions ago. It can still mix up who said something.

## 2026-12-22 — The AI can look at pictures and GIFs (feature)

> For everyone · bot · ai

`!ai` → **Turn on or off** → **Pictures**. When an admin turns it on, the bot can answer about a picture in your message or in the message you reply to. Of a GIF it sees a few moments; of one from Discord's GIF picker, one. Pictures are sent to the AI company the bot uses, the bot keeps no copy, and there is a daily limit per member and per server.

## 2026-12-22 — One answer when a feature is off (fix)

> For staff · bot · settings

Using a command whose feature is turned off in a channel gave two messages saying the same. Now there is one.

## 2026-12-22 — Readable text in every picture (fix)

> For everyone · bot · xp, welcome

The live bot had no font, so rank, welcome and other pictures had tiny text and names with accents could turn into boxes. The bot now brings its own font.

## 2026-12-22 — Turning a feature off in a channel now works (fix)

> For staff · bot · settings

`!setupadvanced` → **Features per channel** saved your choice, but commands kept working. Now a feature that is off somewhere says so, names the channels where it does work, and disappears from Help there. Help, Settings and automatic protection always keep working.

## 2026-12-22 — The AI everywhere, but only when mentioned (feature)

> For staff · bot · ai

`!ai` → **Turn on or off** has a new choice: the bot answers in every channel, but only when someone mentions it.

## 2026-12-22 — Old buttons tell you they expired (fix)

> For everyone · bot · help

Private pages stop working after a few minutes but kept their buttons, and pressing one only gave "interaction failed". The bot now says the page has expired and removes the dead buttons. Game hubs, the starboard page and duels also answer a press sooner.

## 2026-12-22 — A rank picture you can read (improvement)

> For everyone · bot · xp

`!rank` now shows large numbers in the picture, and no longer repeats all of them above it.

## 2026-12-22 — Light speech styles show too (improvement)

> For everyone · bot · uwulock

At **Light**, Pirate, Gangster and UwU left most sentences as typed. They now add a fitting opening or closing line and leave your own words easy to read.

## 2026-12-22 — Setup names your new Staff role (fix)

> For everyone · bot · settings, role

The last page of `/setup` could say "Give your helpers the <@&None> role". It now shows the Staff role that was made for you.

## 2026-12-22 — A speech lock always shows (fix)

> For everyone · bot · uwulock

Under a Pirate, Gangster or UwU lock many ordinary messages came out exactly as typed. At normal strength they now get a fitting opening or closing line when there is no word to change.

## 2026-12-22 — Back works on the self-roles page (fix)

> For everyone · bot · role

**Back** on the self-roles page of the Role Hub always failed. It now returns to the Role Hub, like the other role pages. Settings also say "AI", "XP" and "DM" properly, and "This feature is now on" instead of "Enabled is now on".

## 2026-12-22 — Start a giveaway from `!giveaway` (improvement)

> For everyone · bot · proof_channel

The list of running giveaways now has a **Start a giveaway** button. If giveaways are still off in your server, admins can turn them on right there.

## 2026-12-22 — One switch for the AI, and an answer for the owner (fix)

> For everyone · bot · ai

`!ai` now has **Turn on or off**: off, only in channels you choose, or everywhere. Server admins get an answer right away, without reaching a level first.

## 2026-12-22 — Speech styles that sound like someone (improvement)

> For everyone · bot · uwulock

Pirate, Gangster and UwU now change whole phrases and keep your meaning, names and numbers. Type `!speech` and press **Try a style** to see how you would sound; only you see it.

## 2026-12-22 — Find anything in your own words (feature)

> For everyone · bot · help

Type `!help` followed by what you want, like `!help block a word`, or press 🔎 in Help or Settings, and go straight to the right page.

## 2026-12-22 — See which setting counts where you are (feature)

> For everyone · bot · settings

Settings that differ per channel or per person now say what applies here, why, and offer an undo.

## 2026-12-22 — Setup without dead ends (fix)

> For everyone · bot · settings

Start Setup answers right away, asks each thing once and no longer makes a channel you did not ask for.

## 2026-06-19 — New public bot website (improvement)

A brand-new public website for the bot is taking shape — a marketing + reference site
(features, command reference, changelog, status) separate from the developer dashboard,
plus a public form to send in bugs and suggestions. More to come as it rolls out.

## 2026-06-12 — Owner review inbox on the dashboard (improvement)

The developer dashboard now surfaces an owner review inbox, so feedback and review
notes have a durable home instead of getting lost in chat.

## 2026-06-08 — Command-alias suggestions (feature)

You can now suggest a friendly alias for any command from the dashboard's Aliases page,
with a live check that the alias doesn't collide with an existing command or synonym.
