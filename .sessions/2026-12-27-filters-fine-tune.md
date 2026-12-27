# 2026-12-27 — Automatic filters: the page says what the filters do

> **Status:** `complete`
> **Run type:** owner-directed

- **📊 Model:** claude · low · bug fix
- **📍 Venue:** owner laptop, together with the owner on the live control panel.

## ⟲ Previous-session review

It tested the reason a member reads for one filter. The reason for invite links had the same kind of mistake: it spoke of
other servers, while every invite link goes. Improvement: read every sentence next to the code, not only the one that failed.

## What was done

- **Invite links:** the page, the settings text and the line for the member now say that every Discord invite link counts.
- **A message the bot may not remove** no longer gives a warning, and the other features treat it as a normal message.
- **Caps** says that messages with fewer than 10 letters never count.
- **The seconds** say that they count for three filters, and the other two say where to change them.
- `docs/planning/README.md` no longer calls the filters "to be designed".

## What the owner's own try showed

He was asked, without help, to let invite links through in one channel. He pressed **On** for that channel: "I clicked On
because I thought it allowed links". The filter kept removing them there. On and Off speak about the filter, while a person
thinks about the links. After a picture he said yes to **Filter**, **Allow** and **Same as server** for one channel or category,
on the page and in `!automod`. The switches for the whole server keep On and Off.

## Context delta

- **Discovered by hand:** the blocked words filter already let a message that stayed go on to the later checks; the message
  filters and the picture filter did not.
- **Decisions made alone:** staff get no extra note when a message can not be removed. The page already shows it per channel.

## 🛠 Friction → guard

`test_nobody_is_warned_when_the_message_is_still_there`, `test_the_sentences_say_what_the_filters_do`,
`test_a_place_speaks_about_the_messages_and_the_server_about_the_filter`.

## 💡 Session idea

Let the staff log say it once a day when a filter caught something that the bot was not allowed to remove.

## 📤 Run report

- **Did:** the above.
- **⚑ Self-initiated:** none
- **⚑ Owner decisions needed:** may links to the server itself stay?
- **↪ Next:** the owner's own remarks about the page.

## 📊 Telemetry

| Metric | Value |
|---|---|
| New ideas contributed | 1 |
| Ideas groomed | 0 |
