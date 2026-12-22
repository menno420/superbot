# 2026-12-22 — the AI knows who said what, and bugs show their real status

> **Status:** `complete`
> **Run type:** owner-directed fix

- **📊 Model:** claude · opus-5.6 · high · code
- **📍 Venue:** owner laptop (Windows)

## Order

Owner: "always merge/publish any changes you made. If possible verify they are working well", and the
dashboard "needs to be properly finished and functioning" before it returns.

## Live check of #2511

- Right: the rank picture is readable; the Pictures page saves; a drawn picture was described exactly,
  with its text; of a GIF the bot saw that the circle moved.
- Wrong: it said the member had written the bot's own earlier answer. Replies are stored under the id
  of the member they answer, and `ai_instruction_service.assemble` looked that id up before the role.
  The other way round, a member could be labelled as the assistant. The role now goes first.
- Wrong: it called a sideways movement diagonal. The stills were correct; the instruction now asks to
  compare the moments. A small model can still misjudge this.
- Remembered messages now say that their picture is not shown again.

## Bug list

`parse_bugs` left 21 of 31 bugs "unknown": it only read a bare word after the last dash. It now also
reads a remark in the heading and the entry's Status line. Open: 0009, 0011, 0019.
