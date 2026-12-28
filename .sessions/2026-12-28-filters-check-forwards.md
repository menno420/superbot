# 2026-12-28 — The filters check forwarded messages

> **Status:** `complete`
> **Run type:** owner-directed

- **📊 Model:** opus-5.6 · low · bug fix
- **📍 Venue:** owner laptop, with the owner.

## ⟲ Previous-session review

The one-punishment session found this by reading the message flow and wrote down exactly where to look. It said
itself that nobody had tried it. Improvement: try a finding live when it is written down.

## What was done

- BUG-0045: blocked words, word lists, invites, "links to this server", capitals, `!cleanuphistory` and the scan window read a
  forwarded message too, with each server's own choices. One helper, `utils/message_text.py`. No setting, no migration.
- The staff log of deleted messages shows the forwarded words, so staff see why it went.
- Seen live before the fix: the forward stayed, the same word typed was removed.
- Speed with 1,000 words, per message: 82 µs typed and 79 µs forwarded (81 µs before); reading hidden spellings 418 µs for both
  (415 µs before).
- An independent review found nothing that blocks. It led to the staff log line and two tests of the whole way.

## Context delta

- **Decision made alone:** only protection filters changed. Repeated messages, spam, mentions, swear jar and XP do not look inside a
  forward. Embeds in a forward are not read, as in a normal message.
- **Known:** the text added while forwarding is a message of its own, seen live. So typed and forwarded words are not in one message.

## 🛠 Friction → guard

The tests build a forward from what Discord sends, so a change in discord.py shows up.

## 💡 Session idea

A check that lists new code reading `message.content` in a protection filter, because that is how this gap came to be.

## 📤 Run report

- **Did:** the filters read forwarded messages · **Outcome:** shipped
- **⚑ Self-initiated:** the staff log line
- **⚑ Owner decisions needed:** check pictures inside forwarded messages too (they are sent to OpenAI)
- **⚑ Owner manual steps:** none
- **↪ Next:** ready-made filter settings, or lists by AI. Both wait for a yes.

## 📊 Telemetry

| Metric | Value |
|---|---|
| New ideas contributed | 1 |
| Ideas groomed | 0 |
