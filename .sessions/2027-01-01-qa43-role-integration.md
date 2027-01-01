# 2027-01-01 — Review interrupted expiry without changing access

> **Status:** `complete`
> **📊 Model:** gpt-6

## Context delta

- **Needed but not pointed to:** A role mention can change during a legacy private review.
- **Pointed to but didn’t need:** Previous deployment approvals.
- **Discovered by hand:** Ten changed menu wording cases retained the old control identity.
- **Decisions made alone:** Retire only a reviewed marker and preserve current Discord access.
- **Flagged for maintainer:** Hold startup migration 144 and independent routes.
- **🛠 Friction → guard:** Exercise transport failures after a successful private decision.

## 📤 Run report

#2998 includes #2994, #2996 and #2997. See the role certificate and #2838
for the acceptance split. The first combined run passed 474 PostgreSQL
role checks and two restore checks. General CI caught the old moderation
test double and a view-level authority check. Use the same fresh server
administrator policy for repair and expiry. No release or activation.
