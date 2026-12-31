# 2027-01-01 — Keep expiry audit and permission warnings separate

> **Status:** `complete`
> **📊 Model:** gpt-6

## Context delta

- **Needed but not pointed to:** #2838 comment 8267584962.
- **Pointed to but didn’t need:** Discord and production settings.
- **Discovered by hand:** Checking for a log channel first still allowed creation.
- **Decisions made alone:** One best-effort warning per guild per hour per worker.
- **Flagged for maintainer:** A restart resets the throttle. No durable delivery yet.
- **🛠 Friction → guard:** Refuse provisioning inside the sender itself.

## 📤 Run report

Three red tests before fixes. 67 timer checks passed in the cloud harness.
Independent follow-up verified the warning cannot provision channels. Held
above #2978. Review together with #2976 before any combined staff changes.
