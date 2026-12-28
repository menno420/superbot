# 2026-12-28 — The picture filter checks forwarded pictures

> **Status:** `complete`
> **Run type:** owner-directed

- **📊 Model:** opus-5.6 · low · bug fix
- **📍 Venue:** owner laptop, with the owner.

## ⟲ Previous-session review

The forwarded words (#2776) went live and were seen working. It left pictures out and asked the owner, which was right: they go to
OpenAI. Improvement: that PR waited half an hour for an auto-merge that never switched on after draft became ready. Look at the
merge state once the checks are green.

## What was done

- The picture filter checks pictures in a forward, where a server has it on. Same settings, exempt channels and roles, and staff
  choice; all of those are read before a picture is sent out.
- The setting and `!imagemod` say that forwarded pictures are sent to OpenAI too.
- The staff log of deleted messages names the forwarded files.

## Context delta

- **Decision made alone:** only the protection filter looks at forwarded pictures. The AI chat does not.

## 🛠 Friction → guard

A test for every way the filter can be off checks that a forwarded picture is then not sent out.

## 💡 Session idea

Remember the outcome for a picture for a few minutes, so the same picture forwarded many times is sent out once.

## 📤 Run report

- **Did:** forwarded pictures are checked · **Outcome:** shipped
- **⚑ Self-initiated:** file names in the staff log
- **⚑ Owner decisions needed:** none
- **⚑ Owner manual steps:** none
- **↪ Next:** ready-made filter settings, or lists by AI. Both wait for a yes.

## 📊 Telemetry

| Metric | Value |
|---|---|
| New ideas contributed | 1 |
| Ideas groomed | 0 |
