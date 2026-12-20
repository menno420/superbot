# 2026-12-20 — fresh-server test report, batch 1: log privacy

> **Status:** `in-progress`
> **Run type:** runtime bugfix · owner-directed (unattended overnight)

- **📊 Model:** opus-5 · high · runtime bugfix
- **📍 Venue:** cloud-container (fleet-manager root; superbot attached mid-session, hooks not loaded)
- **🔗 Session:** [session_01QRypXZbCchTkRD6TwHVYxM](https://claude.ai/code/session_01QRypXZbCchTkRD6TwHVYxM) · "SuperBot ChatGPT test issues"

## Order

Owner, session prompt: fix the most important problems ChatGPT found testing SuperBot
end-to-end in a fresh server ("SuperBot Test 2026-12-20"). Privacy first. Batch 1:

1. Message edits/deletes in private channels leak into a log readable by more people;
   a command from a closed private ticket showed up in #server-log.
2. Setup-created #mod-log readable by @everyone; warn when an existing log channel is public.

In progress — scope above; the record is written at close.
