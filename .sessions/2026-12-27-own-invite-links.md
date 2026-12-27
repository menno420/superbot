# 2026-12-27 — Automatic filters: links to the server itself

> **Status:** `complete`
> **Run type:** owner-directed

- **📊 Model:** claude · low · feature build
- **📍 Venue:** owner laptop, with the owner.

## ⟲ Previous-session review

It read the whole site and corrected words. The open question about the server's own links stayed a question with one advice
for every server. The owner's answer was better: let each server choose. Improvement: when servers may want different things,
offer the choice instead of a new default.

## What was done

- **Links to this server**, a line under Invite links with the same three buttons, on the page and in `!automod`. The owner said
  yes to a picture of it.
- `services/own_invites.py` asks Discord where a link leads and remembers it for ten minutes. An expired link, no answer within
  three seconds, more than three links, or an address that is not quite an invite counts as a link to another server.
- Discord is only asked where somebody allowed these links, so other servers notice nothing.

## Context delta

- **Discovered by hand:** a filter can now be a part of another one (`Filter.within`). It has no action and no rule of its own.
- **Decisions made alone:** a channel on the old list "Channels the filters skip" gets no separate choice for this line when it
  leaves the list; it follows Invite links.

## 🛠 Friction → guard

`test_every_link_has_to_lead_here`, `test_links_to_this_server_stay_only_where_somebody_allowed_them`, and the test that compares
the page with the bot now covers a filter within a filter.

## 💡 Session idea

A server could name a few friendly servers whose links may stay too. The same lookup would do.

## 📤 Run report

- **Did:** the above.
- **⚑ Self-initiated:** none
- **⚑ Owner decisions needed:** none
- **↪ Next:** see it work in the test server, then the rest of the filters list.

## 📊 Telemetry

| Metric | Value |
|---|---|
| New ideas contributed | 1 |
| Ideas groomed | 0 |
