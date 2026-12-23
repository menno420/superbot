# 2026-12-23 — counting: three wrong answers Codex found in the new maths

> **Status:** `complete`
> **Run type:** bugfix · follow-up to #2547

- **📊 Model:** opus-5.6 · low · runtime bugfix
- **📍 Venue:** cloud-container
- **🔗 Session:** [session_01QRypXWXiviJAJbgQCBqUYR](https://claude.ai/code/session_01QRypXWXiviJAJbgQCBqUYR)

## Order

Codex reviewed #2547; the PR merged with its three P2 findings unanswered. All three reproduced on `main`.

## What was done

- `sign(θ) + 20` counted as 21. Functions with steps or corners are refused next to a letter without a
  value, and the samples now include negative ones.
- `floor(10^12 + 3/4)` rounded up. Only a few rounding steps count as dust now. The final answer and
  the `=` check had the same fault.
- `∫(0 to 1) 1/x dx` gave 7. An integral is worked out twice with different slices and refused when the
  answers differ.

Sampling is still no mathematical proof; a made-up expression that hides a tiny dependence on θ can
pass. For a counting game that is accepted.

## Previous-session review

#2547 was flipped to complete without checking for a review: the workflow asks Codex by itself when the
card is ready, and auto-merge does not wait. Improvement: read `/pulls/{n}/comments` before calling a
merged PR done.

## 💡 Session idea

None beyond the one in `2026-12-23-counting-real-maths.md`; a second one would be filler.
