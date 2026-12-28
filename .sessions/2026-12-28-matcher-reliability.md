# 2026-12-28 — Word matcher: invisible messages and disguised stars

> **Status:** `in-progress`
> **Run type:** owner-directed

- **📊 Model:** opus-5.6 · low · bug fix
- **📍 Venue:** owner laptop, with the owner.

## What was done

- BUG-0040 and BUG-0041 reproduced and fixed in `disbot/utils/text_obfuscation.py`; details in the bug book.
- 22 of the new test cases fail on the code before this change.
- 20,000 random cases: the same answers as before, apart from the crash. List of 1,001 words: strict 0.17 ms, counting 1.1 ms, as before.
