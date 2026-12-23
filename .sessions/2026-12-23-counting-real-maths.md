# 2026-12-23 — counting: accept maths the way people write it

> **Status:** `in-progress`
> **Run type:** runtime improvement · owner-directed live

- **📊 Model:** opus-5.6 · low · runtime improvement
- **📍 Venue:** cloud-container
- **🔗 Session:** [session_01QRypXWXiviJAJbgQCBqUYR](https://claude.ai/code/session_01QRypXWXiviJAJbgQCBqUYR)

## Order

Owner, live, with screenshots: "Find out if you can improve the counting cog and it's parser.
These equations were not accepted, only the simplest ones are."

## Plan

Replace the Python-syntax evaluation in `cogs/counting/parsing.py` with a small grammar that reads
written maths (√ − × ÷ log₂ ⌊⌋ |x| Σ ∫ sin² 1+2+…+16), with one work limit for every expression.
