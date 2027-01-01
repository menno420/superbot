# 2027-01-01 — Private grant reads and staff review

> **Status:** `complete`
> **📊 Model:** gpt-6

## Context delta

- **Needed but not pointed to:** Application and default JSONB codecs.
- **Pointed to but didn’t need:** Discord and dashboard sessions.
- **Discovered by hand:** Numeric equality accepted a float as a recipient.
- **Decisions made alone:** Cast the allowlisted JSON projection to text in SQL.
- **Flagged for maintainer:** No production delivery, erasure or schema registration.
- **🛠 Friction → guard:** Exercise both database codecs against the same query.

## 📤 Run report

Dormant follow-up to #2982. Reuse existing storage locks, enrollment and
review holds. Check #2838 for CI. Keep user delivery private, reauthorize
each page, send no cursor and hold no transaction during network I/O.
