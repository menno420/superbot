# 2026-12-30 — QA31 role expiry recovery

- **Status:** in-progress
- **Run type:** manual
- **Scope:** Missing Discord role cache entries and role loss while awaiting a member. No migration or activation of independent grants.
- **Evidence:** Five isolated failures before and five passes after the change on Python 3.10 with discord.py 2.7.1 and mocked I/O. Verify full suite, review and release separately.
- **Next:** Check an expired disposable timer after permission recovery. Preserve independent grant and delegated administration holds. No READY.
