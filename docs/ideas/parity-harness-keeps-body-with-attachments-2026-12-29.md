# Parity harness: keep the message body when a file is attached

> **Status:** `ideas` — session idea (2026-12-29, Q-0089), from the first-quest build
> (PR #2822). Not built.
> **Subsystem:** none (the parity harness).

## The gap

`parity/harness/fake_http.py::_params_payload` reads `params.payload`. When a message carries a
file, discord.py puts the whole body in the multipart `payload_json` part and `payload` is empty,
so the golden records only `{"_files": ["world.jpg"]}`: no text, no buttons. Every menu with a
picture above it is invisible to the golden net. Rewriting the Explore screen changed nothing in
`sweep_world.json`, `sweep_games.json` or `sweep_slash_games.json` (main and branch captured
identically on 2026-12-29).

The fake webhook adapter has the same hole for interaction edits that send `multipart`.

## The idea

Merge `payload_json` into the captured payload, then re-capture the corpus once, in its own PR
with no behaviour change. Wait until the held release has merged, so that no open PR's goldens
conflict. The goldens were already stale on `main` on 2026-12-29, so the same pass refreshes them.

## Why it is worth having

The goldens exist to catch a screen changing by accident. Today they cannot for the screens members
see most.
