# 2026-12-25 — Rock Paper Scissors in ten variations

> **Status:** `complete`
> **Run type:** owner-directed

- **📊 Model:** claude · opus-5.6 · low · feature build
- **📍 Venue:** owner laptop (Windows), the Discord app as the owner and Chrome as an ordinary member

## Done

- The owner asked for more variations that are easy to find, each with a couple of extra choices. Classic, Lizard & Spock,
  Elements, Human & Robot, Wolf & Ghost, Tree & Lightning, Snake & Dragon: 3 to 15 choices, two more each time, and
  every choice beats half of the others. Next to those Fire, Water, Grass; Chess; Elephant, Human, Ant.
- One list at the top of the menu, and `!rps` opens that menu. It counts for a quick round, a bet, a challenge, a
  tournament and the rules.
- Fixed: in a tournament the second player could read the first one's choice, and the chat AI played along in match
  channels. A challenge that ran out of time kept its button.
- Research: David Lovelace's RPS-7 to RPS-15 (umop.com/rps.htm) and the Wikipedia article. The step of 13 is ours.

## ⟲ Previous-session review

#2626 rebuilt the tournament and tested its clocks and money, but nobody asked whether the opponent can see the choice.
Playing it with two real accounts showed that in the first round.

## 💡 Session idea

"Minus one" from Korea: both show two choices, then each takes one away. It fits every variation.
