# 2026-12-21 — live test 3, batch 1: ticket transcripts and `#proof` permissions

> **Status:** `in-progress`
> **Run type:** owner-directed fix

- **📊 Model:** claude · high · bug fix
- **📍 Venue:** cloud-container
- **🔗 Session:** [session_01QRypXYbLXWiVb3EqmWMeDH](https://claude.ai/code/session_01QRypXYbLXWiVb3EqmWMeDH) · "SuperBot live test 3 fixes"

## Order

Owner: fix the findings from ChatGPT's third live test, P1s first, in three batches that follow
the report's "recommended next three fixes". This is batch 1, *"Privacy and permission
integrity"*.

About to:

1. warn, and ask for a confirm, when a ticket transcript log is a channel @everyone can read;
2. save `#proof`'s exact permissions when prize access is granted and put exactly that back
   when it ends.
