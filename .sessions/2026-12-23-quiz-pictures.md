# 2026-12-23 — backgrounds for quizzes and rankings

> **Status:** `complete`
> **Run type:** owner-directed build

- **📊 Model:** claude · opus-5.6 · low · feature
- **📍 Venue:** owner laptop (Windows)

## Order

The owner asked how quizzes and rankings could look better and be more customizable, *"could we have some
custom backgrounds for it?"*, saw two examples, and said *"Build it"*.

## Done

- Ten backgrounds drawn in code, one per quiz topic and per kind of leaderboard.
- Quiz: a banner above each question and a result picture. Leaderboards: a podium with avatars.
- One style per server, with an example before it is saved.

## Checks

- `tests/unit/views/test_score_pictures.py`; the live check is in `docs/subsystems/leaderboard.md`.

## 💡 Session idea

A contact sheet of every picture, made in CI, would show a layout mistake at a glance.

## ⟲ Previous-session review

The live test found a crowded card that tests missed; this time every picture was looked at before wiring.
