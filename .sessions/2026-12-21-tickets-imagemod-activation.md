# 2026-12-21 — tickets safe and easy; image moderation actually activates

> **Status:** `complete`
> **Run type:** owner-directed fix (live)

- **📊 Model:** opus-5 · high · runtime bugfix
- **📍 Venue:** cloud-container
- **🔗 Session:** [session_01QRypXZbCchTkRD6TwHVYxM](https://claude.ai/code/session_01QRypXZbCchTkRD6TwHVYxM) · "SuperBot ChatGPT test issues"

## Order

Owner, live, 2026-12-21: *"find out if the tickets work easily and also the image automod, it
should be activated properly"*.

## What was found

**Tickets.** The flow already holds together: `!ticketsetup` gives a no-typing panel (staff
dropdown, auto-created transcript channel, Enable, Post panel), and `/setup` has a tickets step. The
2026-12-20 test ran a ticket end to end. Four problems:

- **Privacy (real bug):** `open_ticket` creates the channel first and makes it private in a second
  step. If that step failed (the bot missing a permission, or the channel not in cache), it logged
  and carried on, so the "private" ticket stayed readable by everyone who could see the category.
- `!ticket add` on someone who could already see the ticket said "➕ Added" (the report's "adding
  the opener again also reports success").
- `!ticket remove` could lock the opener out of their own ticket.
- `!ticketpanel` before setup posted a panel that answered every member "not set up".

**Image moderation.** The plumbing is in place: the cog loads in production, `openai` is in
`requirements.txt`, and `OPENAI_API_KEY` is set on the Railway worker (variable names read via
GraphQL, not values). Three activation traps:

- Master switch **and** all four categories defaulted off, so switching the master on scanned
  nothing, silently.
- The bot sent OpenAI only the image **URL** and relied on OpenAI to download it. A live probe
  (2026-12-21) got `400 image_url_unavailable` ("Could not download file from URL provided") for a
  public Wikimedia PNG. Whether OpenAI can fetch Discord CDN links was not measured.
- It fails open, logging only, so a missing or refused key looks exactly like "on". The container's
  own `OPENAI_API_KEY` is valid (`/v1/models` 200) but is refused for moderation (`403`), so
  production's key can't be judged from here.

## What was done

- **Tickets:** opening now fails closed. If the channel can't be made private, or can't be
  resolved (cache miss, then `fetch_channel`), it is deleted and the member is told which
  permissions the bot needs. `!ticket add` says "can already see this ticket" when nothing would
  change. `!ticket remove` refuses the opener. `!ticketpanel` refuses before setup and points at
  `!ticketsetup`.
- **Image moderation:**
  - Images are sent as bytes (`data:` URL, up to 4 MB). The plain URL is the fallback when the
    image is larger, can't be read, or the inline scan errors.
  - Sexual, violence and hate default **on** beneath the master switch, which stays off. Turning
    the master on is now enough. Harassment stays opt-in: on images it mostly fires on meme text.
  - `!imagemod` (and its Help entry) states plainly whether images are being scanned: Off, "On,
    but every category is off", or Active. It also carries **🔎 Test image scanning**
    (managers only), which runs one generated image through the real classifier and reports
    success or the exact cause (no key, HTTP 401/403, empty reply).

## Decisions

- Image moderation is **not** switched on for any server. It sends member images to OpenAI, so
  each server opts in (privacy hint on the setting). Not added to `/setup` presets for the same
  reason.
- Existing servers that stored explicit category values keep them; only unset categories pick up
  the new defaults.

## Verification

- New `tests/unit/services/test_tickets_imagemod_activation.py` (26 tests).
  - The fail-closed, already-has-access and opener-removal tests fail on the old
    `ticket_mutation.py` (4 failed) and pass now.
  - Updated: `test_ticket_mutation.py` (the success test now uses a real text-channel mock;
    "skip privacy" is no longer a path) and the image-moderation default tests (they pin "master off,
    categories ready" instead of "everything off").
- Full suite: 14205 passed, 49 skipped, exit 0. `check_quality.py --check-only` exit 0;
  `mypy disbot/` clean (897 files); `check_architecture.py --mode strict` exit 0.

## Review

- **Codex round 1** (on a9acae9): clean, `has_any_findings: false`.
- **Gemini:** HTTP 503 (service unavailable). Not retried, since Codex answered.
- **Residue:** nothing here was run against a live Discord server or production's OpenAI key. The
  🔎 button is how to confirm that the production key can use moderation, and whether data-URL
  input is accepted. If inline scanning fails, the URL fallback keeps the old behaviour.

## Re-check in "SuperBot Test 2026-12-20"

1. `!imagemod` → shows **Off**. Press **⚙️ Change settings** → switch **Enabled** on → `!imagemod`
   shows **Active**.
2. Press **🔎 Test image scanning**. Expect "✅ Image scanning works". If it reports HTTP 401/403,
   the production key lacks moderation access.
3. Open a ticket from the panel. It appears under Tickets, visible only to you, Staff and the bot.
4. In the ticket, `!ticket add @yourself` → "can already see this ticket". `!ticket remove
   @opener` → refused.
5. In a server without ticket setup, `!ticketpanel` → points at `!ticketsetup` and posts nothing.

## Close

Flipped `complete` after the Codex verdict. The merge and Railway deploy check are recorded in the
fleet-manager thread entry.
