# Ideas for the adventures (2027-01-01)

> **Status:** `ideas` — for a brainstorm with the owner. Not a plan and not approved, except where a line says so.
> **Subsystem:** adventure

What exists is in [the adventure folio](../subsystems/adventure.md). Already planned, so not repeated here: your own hero, an
endless dungeon, team against team, a raid for the whole server ([the plan](../planning/adventure-engine-plan-2026-12-24.md)).

## From the owner

### Typed moves that count

He asked whether he can type *"I throw a spear I found on the ground and hit the enemy in his nek. while he is distracted my
teammate hits him from behind and he falls face first onto the spear"*, and on hearing that it becomes a button: *"That means
writing a story right now is basically pointless since it just connects to exisitng actions"*. He is thinking about typed
moves and more ideas of his own; those come first when he brings them.

**Today** (`services/adventure/listener.py`): the AI picks one of the open buttons or "none", and the words are thrown away. Tried with
the real model in a dragon fight, three times each: his sentence became Attack twice and "none" once; "I kick sand in his eyes
and then stab him" was "none" every time, because its instructions forbid dropping a second action.

**Proposed, not approved:**

1. Every typed action counts, also several steps or a made-up weapon. It still uses one kind of move for the dice.
2. The storyteller gets the words and tells the turn that way, within the channel's [story
   mode](../subsystems/adventure.md#story-modes-and-picture-levels).
3. The dice decide how well it goes: a blocked blow is the plan going wrong.
4. A teammate may be described, but chooses their own move.
5. A clever idea that uses the scene gives a small bonus.

**Tried outside the bot**, his exact words, six runs over two modes and three results: the spear was in all six, and a blocked
blow was told as the plan failing. Two things to solve: in Open the enemy read as dead both times it was only hurt, and in
Standard the fall onto the spear disappeared.

**To decide together:** how big the bonus is and who judges it; whether a typed plan may cost something when it fails; whether other
players see the words before the turn ends; what happens with two typed plans that contradict each other.

**To keep in mind:** the words are not stored or moderated now. Shown to others they need the safety check, and a player must not be able
to write a result ("and then the dragon is dead") or an instruction to the AI.

## Suggested by the agent

### Small

- **Say it under the button too.** An optional line with a normal button press, so flavour never costs a wrong guess.
- **More room for the idea of a story.** It is 150 characters now; a richer idea needs more.
- **Try again with a hint.** A refused idea says which mode would allow it, to an admin.
- **Choose the mood** when inventing: funny, scary, mystery, heroic. Separate from how rough it may get.
- **A preview before the first turn** of an invented story: title, mode and a warning of its themes, so that somebody can still
  step out.

### Medium

- **A scene that answers.** Sometimes ask an open question with no buttons ("The guard wants to know why you are here"), and let the AI
  judge which skill the answer uses.
- **Things you make up can stay.** The spear becomes an item for the rest of the story, within a limit and with no numbers of its own.
- **Combined moves.** Two players who describe the same plan in one turn get a shared moment and a small bonus.
- **The best line.** At the end everybody votes for the best typed move; it goes in the story's recap.
- **A recap to share.** One post at the end: what happened, the best lines and a picture.
- **The host sets the pace of the telling:** short and quick, or long and rich.

### Large

- **A true Dungeon Master mode.** The AI also writes the next scene from what was typed, inside fixed limits for health, items and
  length. The biggest change, and the one that most needs the owner's limits for cost and for what it may invent.
- **A world that remembers.** Endings of a server come back in later stories: the village you saved, the villain who got away.

### Bot-wide

- **The same mode for other AI replies.** The normal chat answers could follow a channel's mode too, so that a children's channel is
  one choice.
- **A cost page for the owner.** What the AI cost for each server this month, next to the limits.

## A first step, if he wants one

Typed moves 1 to 3, without the bonus: no change to dice or balance, and no migration. The bonus after that, tried with the simulator.
