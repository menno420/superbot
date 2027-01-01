/* ============================================================================
   SuperBot — SPA data layer (window.SBDATA)
   GENERATED FROM botsite/data/site.json — DO NOT EDIT BY HAND.
   Regenerate: python3.10 scripts/export_dashboard_data.py   (or -m botsite.site_data)
   Served live by the /data.js route; this committed copy is the static fallback.
   ========================================================================== */

const ICONS = {
  "gamepad": "<line x1=\"6\" y1=\"11\" x2=\"10\" y2=\"11\"/><line x1=\"8\" y1=\"9\" x2=\"8\" y2=\"13\"/><line x1=\"15\" y1=\"12\" x2=\"15.01\" y2=\"12\"/><line x1=\"18\" y1=\"10\" x2=\"18.01\" y2=\"10\"/><rect x=\"2\" y=\"6\" width=\"20\" height=\"12\" rx=\"6\"/>",
  "shield": "<path d=\"M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z\"/>",
  "cpu": "<path d=\"M12 3v3M12 18v3M5 12H2M22 12h-3\"/><rect x=\"6\" y=\"6\" width=\"12\" height=\"12\" rx=\"3\"/><circle cx=\"12\" cy=\"12\" r=\"2\"/>",
  "wrench": "<path d=\"M14 4l3 3-8 8H6v-3l8-8z\"/><path d=\"M5 20h14\"/>",
  "star": "<path d=\"M12 3l2.5 5.5L20 9l-4 4 1 6-5-3-5 3 1-6-4-4 5.5-.5L12 3z\"/>",
  "music": "<path d=\"M9 18V5l11-2v13\"/><circle cx=\"6\" cy=\"18\" r=\"3\"/><circle cx=\"17\" cy=\"16\" r=\"3\"/>",
  "search": "<circle cx=\"11\" cy=\"11\" r=\"7\"/><path d=\"M21 21l-4-4\"/>",
  "chevron": "<path d=\"M9 6l6 6-6 6\"/>",
  "arrow": "<path d=\"M5 12h14M13 6l6 6-6 6\"/>",
  "back": "<path d=\"M19 12H5M11 6l-6 6 6 6\"/>",
  "plus": "<path d=\"M12 5v14M5 12h14\"/>",
  "check": "<path d=\"M20 6L9 17l-5-5\"/>",
  "spark": "<path d=\"M12 3v18M3 12h18\" opacity=\".5\"/><path d=\"M12 7l1.5 3.5L17 12l-3.5 1.5L12 17l-1.5-3.5L7 12l3.5-1.5z\"/>",
  "comment": "<path d=\"M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z\"/>",
  "activity": "<path d=\"M22 12h-4l-3 9L9 3l-3 9H2\"/>",
  "clock": "<circle cx=\"12\" cy=\"12\" r=\"9\"/><path d=\"M12 7v5l3 2\"/>",
  "tag": "<path d=\"M3 7v5l8 8 7-7-8-8H3z\"/><circle cx=\"7.5\" cy=\"8.5\" r=\"1.5\"/>",
  "coin": "<circle cx=\"12\" cy=\"12\" r=\"9\"/><path d=\"M12 7v10M9.5 9.5h3a2 2 0 0 1 0 4H10a2 2 0 0 0 0 4h3.5\"/>",
  "sliders": "<line x1=\"4\" y1=\"8\" x2=\"20\" y2=\"8\"/><line x1=\"4\" y1=\"16\" x2=\"20\" y2=\"16\"/><circle cx=\"9\" cy=\"8\" r=\"2.2\"/><circle cx=\"15\" cy=\"16\" r=\"2.2\"/>"
};

const AREAS = [
  {
    "id": "server",
    "name": "Running the server",
    "icon": "shield",
    "color": "var(--sky)",
    "title": "Keep your server in order",
    "tagline": "Welcome people, stop spam, answer questions and keep a log.",
    "description": "Everything for the people who run the server: greetings, filters, warnings, tickets, roles, channels and settings.",
    "points": [
      "Administration",
      "Automatic filters",
      "Channels",
      "Cleanup",
      "Diagnostics"
    ]
  },
  {
    "id": "members",
    "name": "Members",
    "icon": "star",
    "color": "var(--pink)",
    "title": "Something for every member",
    "tagline": "Levels, coins, thank-you points and small extras.",
    "description": "What members do and earn: levels, coins, sign-ups, reminders and a bit of fun.",
    "points": [
      "420",
      "Community",
      "Community Spotlight",
      "Economy",
      "Event sign-ups"
    ]
  },
  {
    "id": "games",
    "name": "Games",
    "icon": "gamepad",
    "color": "var(--g)",
    "title": "Games, ready to play",
    "tagline": "Play in the chat, alone or against each other.",
    "description": "Games members can play right in chat: cards, dice, fishing, word games, stories and more, and help with games you play elsewhere.",
    "points": [
      "Adventures",
      "Blackjack",
      "Bloons TD 6",
      "Chicken farm",
      "Counting"
    ]
  },
  {
    "id": "ai",
    "name": "AI",
    "icon": "spark",
    "color": "var(--indigo)",
    "title": "Talk to it",
    "tagline": "Optional AI answers. Off until you switch them on.",
    "description": "Let the bot answer questions in the channels you choose.",
    "points": [
      "AI answers",
      "More commands grouped under this area",
      "Searchable on the Commands page"
    ]
  },
  {
    "id": "other",
    "name": "More",
    "icon": "spark",
    "color": "var(--g-bright)",
    "title": "Everything else",
    "tagline": "Handy extras that round out the bot.",
    "description": "Additional commands that don't fit a single category — odds and ends that are still worth a look.",
    "points": [
      "More commands grouped under this area",
      "Searchable on the Commands page",
      "Each with its own reference page"
    ]
  }
];

const COMMANDS = [
  {
    "name": "+prize",
    "area": "server",
    "feature": "proof_channel",
    "status": "finished",
    "summary": "Lets a winner into the #proof channel to post proof.",
    "description": "Lets a winner into the #proof channel to post proof.",
    "words": "Grant a winner exclusive access to #proof.",
    "usage": "+prize @winner",
    "aliases": [],
    "permissions": "Members with Manage Channels",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "-prize",
    "area": "server",
    "feature": "proof_channel",
    "status": "finished",
    "summary": "Ends a winner's turn in #proof and puts the channel back as it was.",
    "description": "Ends a winner's turn in #proof and puts the channel back as it was.",
    "words": "End the prize session and put #proof's permissions back.",
    "usage": "-prize",
    "aliases": [],
    "permissions": "Members with Manage Channels",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "420",
    "area": "members",
    "feature": "four_twenty",
    "status": "finished",
    "summary": "Opens the 420 page: wisdom and number facts.",
    "description": "Opens the 420 page: wisdom and number facts.",
    "words": "Open the 🍃 420 panel — rotating wisdom and number trivia.",
    "usage": "!420",
    "aliases": [
      "fourtwenty",
      "fourtwenty420"
    ],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "admin",
    "area": "server",
    "feature": "admin",
    "status": "in-progress",
    "summary": "Opens everything for administrators.",
    "description": "Opens everything for administrators.",
    "words": "Open the Admin control panel (administrator only).",
    "usage": "/admin",
    "aliases": [],
    "permissions": "Administrators",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "adminmenu",
    "area": "server",
    "feature": "admin",
    "status": "in-progress",
    "summary": "Opens everything for administrators.",
    "description": "Opens everything for administrators.",
    "words": "Open the interactive admin control panel.",
    "usage": "!adminmenu",
    "aliases": [
      "admin"
    ],
    "permissions": "Administrators",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "adventure",
    "area": "games",
    "feature": "adventure",
    "status": "in-progress",
    "summary": "Play a story with choices, dice and fights: together, or alone.",
    "description": "Play a story with choices, dice and fights: together, or alone.",
    "words": "Open the adventure menu.",
    "usage": "!adventure",
    "aliases": [
      "adventures"
    ],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "adventuremode",
    "area": "games",
    "feature": "adventure",
    "status": "in-progress",
    "summary": "Sets how rough adventure stories and pictures may get, from child-friendly to nearly no limits.",
    "description": "Sets how rough adventure stories and pictures may get, from child-friendly to nearly no limits.",
    "words": "Choose how rough adventure stories and pictures may get.",
    "usage": "!adventuremode",
    "aliases": [
      "storymode"
    ],
    "permissions": "Administrators",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "ai",
    "area": "ai",
    "feature": "ai",
    "status": "in-progress",
    "summary": "Opens the menu for AI answers.",
    "description": "Opens the menu for AI answers.",
    "words": "Open the AI Platform panel.",
    "usage": "!ai",
    "aliases": [],
    "permissions": "Administrators",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "ai forget",
    "area": "ai",
    "feature": "ai",
    "status": "in-progress",
    "summary": "Makes the AI forget the conversation in this channel.",
    "description": "Makes the AI forget the conversation in this channel.",
    "words": "Flush the chat-memory cache for THIS channel.",
    "usage": "!ai forget",
    "aliases": [],
    "permissions": "Administrators",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "ai policy",
    "area": "ai",
    "feature": "ai",
    "status": "in-progress",
    "summary": "Shows whether the AI may answer in a channel, and which setting decides that.",
    "description": "Shows whether the AI may answer in a channel, and which setting decides that.",
    "words": "Show the effective AI policy for a channel (dry-run resolver).",
    "usage": "!ai policy",
    "aliases": [],
    "permissions": "Administrators",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "ai settings",
    "area": "ai",
    "feature": "ai",
    "status": "in-progress",
    "summary": "Opens the settings for AI answers.",
    "description": "Opens the settings for AI answers.",
    "words": "Open the AI Platform settings panel directly.",
    "usage": "!ai settings",
    "aliases": [],
    "permissions": "Administrators",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "ai status",
    "area": "ai",
    "feature": "ai",
    "status": "in-progress",
    "summary": "Shows whether the AI is available and working.",
    "description": "Shows whether the AI is available and working.",
    "words": "The ai status command.",
    "usage": "!ai status",
    "aliases": [],
    "permissions": "Administrators",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "ai usage",
    "area": "ai",
    "feature": "ai",
    "status": "in-progress",
    "summary": "Bot owner only. View usage, calls and image capacity.",
    "description": "Bot owner only. View usage, calls and image capacity.",
    "words": "",
    "usage": "/ai usage",
    "aliases": [],
    "permissions": "Administrators",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "ai why-no-response",
    "area": "ai",
    "feature": "ai",
    "status": "in-progress",
    "summary": "Shows why the AI did not answer lately.",
    "description": "Shows why the AI did not answer lately.",
    "words": "Show the most recent denials / skips for this guild.",
    "usage": "!ai why-no-response",
    "aliases": [],
    "permissions": "Administrators",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "ascend",
    "area": "games",
    "feature": "mining",
    "status": "in-progress",
    "summary": "Climbs one level up in the mine.",
    "description": "Climbs one level up in the mine.",
    "words": "Climb one mining band back toward the surface.",
    "usage": "!ascend",
    "aliases": [],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "assignroles",
    "area": "server",
    "feature": "role",
    "status": "in-progress",
    "summary": "Gives everyone the roles they have earned by time in the server, right now.",
    "description": "Gives everyone the roles they have earned by time in the server, right now.",
    "words": "Manually run time-based role assignment for all members.",
    "usage": "!assignroles",
    "aliases": [],
    "permissions": "Administrators",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "automod",
    "area": "server",
    "feature": "automod",
    "status": "in-progress",
    "summary": "Shows which automatic filters work in each channel, and lets you change them.",
    "description": "Shows which automatic filters work in each channel, and lets you change them.",
    "words": "See and choose which automatic filters work in each channel.",
    "usage": "!automod",
    "aliases": [],
    "permissions": "Members with Manage Server",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "avatar",
    "area": "members",
    "feature": "utility",
    "status": "finished",
    "summary": "Shows someone's profile picture.",
    "description": "Shows someone's profile picture.",
    "words": "Display a user's avatar.",
    "usage": "!avatar",
    "aliases": [],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "bait",
    "area": "games",
    "feature": "fishing",
    "status": "in-progress",
    "summary": "Buy bait and put it on your hook. Bait attracts bigger fish.",
    "description": "Buy bait and put it on your hook. Bait attracts bigger fish.",
    "words": "Load fishing bait — a consumable that pulls catches toward bigger fish.",
    "usage": "!bait",
    "aliases": [
      "baitshop",
      "buybait"
    ],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "balance",
    "area": "members",
    "feature": "economy",
    "status": "in-progress",
    "summary": "Shows how many coins you or another member has.",
    "description": "Shows how many coins you or another member has.",
    "words": "Show your (or another user's) current coin balance.",
    "usage": "!balance",
    "aliases": [
      "bal",
      "wallet"
    ],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "ban",
    "area": "server",
    "feature": "moderation",
    "status": "in-progress",
    "summary": "Bans a member from the server.",
    "description": "Bans a member from the server.",
    "words": "Ban a member from the server.",
    "usage": "!ban",
    "aliases": [],
    "permissions": "Moderators",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "bjstart",
    "area": "games",
    "feature": "blackjack",
    "status": "finished",
    "summary": "Starts a waiting Blackjack tournament now.",
    "description": "Starts a waiting Blackjack tournament now.",
    "words": "Manually start a pending Blackjack tournament early.",
    "usage": "!bjstart",
    "aliases": [],
    "permissions": "Administrators",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "bjstatus",
    "area": "games",
    "feature": "blackjack",
    "status": "finished",
    "summary": "Shows how the Blackjack tournament is going.",
    "description": "Shows how the Blackjack tournament is going.",
    "words": "Show the current tournament status.",
    "usage": "!bjstatus",
    "aliases": [],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "bjtournament",
    "area": "games",
    "feature": "blackjack",
    "status": "finished",
    "summary": "Starts a Blackjack tournament. You can set the entry fee, the number of rounds and the minutes to join.",
    "description": "Starts a Blackjack tournament. You can set the entry fee, the number of rounds and the minutes to join.",
    "words": "Start a Blackjack tournament.",
    "usage": "!bjtournament [entry_fee] [rounds] [mins]",
    "aliases": [
      "bjtourn"
    ],
    "permissions": "Administrators",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "blackjack",
    "area": "games",
    "feature": "blackjack",
    "status": "finished",
    "summary": "Play Blackjack against the bot or another member, with or without a bet.",
    "description": "Play Blackjack against the bot or another member, with or without a bet.",
    "words": "Play blackjack. !bj [bet] or !bj @player [bet].",
    "usage": "!blackjack",
    "aliases": [
      "bj"
    ],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "boathouse",
    "area": "games",
    "feature": "fishing",
    "status": "in-progress",
    "summary": "Build a Boathouse, so your energy comes back faster. Costs coral and wood.",
    "description": "Build a Boathouse, so your energy comes back faster. Costs coral and wood.",
    "words": "Build a Boathouse — the coral+wood structure that refills energy faster.",
    "usage": "!boathouse",
    "aliases": [
      "moorings",
      "boat"
    ],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [
      "!sail",
      "!tidepool",
      "!dock"
    ],
    "planned": []
  },
  {
    "name": "botinfo",
    "area": "members",
    "feature": "utility",
    "status": "finished",
    "summary": "Shows how many servers the bot is in, how long it has been on, its speed and its version.",
    "description": "Shows how many servers the bot is in, how long it has been on, its speed and its version.",
    "words": "Show information about the bot — servers, uptime, latency, version.",
    "usage": "!botinfo",
    "aliases": [
      "about"
    ],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "btd6",
    "area": "games",
    "feature": "btd6",
    "status": "in-progress",
    "summary": "Opens the Bloons TD 6 menu: towers, rounds, events and your stats.",
    "description": "Opens the Bloons TD 6 menu: towers, rounds, events and your stats.",
    "words": "BTD6 Assistant — open the panel, or run a subcommand (income/round/…).",
    "usage": "!btd6",
    "aliases": [],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "btd6 ask",
    "area": "games",
    "feature": "btd6",
    "status": "in-progress",
    "summary": "Answers a question about Bloons TD 6.",
    "description": "Answers a question about Bloons TD 6.",
    "words": "Deterministic Q&A (with optional AI augmentation).",
    "usage": "!btd6 ask",
    "aliases": [],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "btd6 ct",
    "area": "games",
    "feature": "btd6",
    "status": "in-progress",
    "summary": "Shows the current Contested Territory events and their relic tiles.",
    "description": "Shows the current Contested Territory events and their relic tiles.",
    "words": "Browse active Contested Territory events and their relic tiles.",
    "usage": "!btd6 ct",
    "aliases": [],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "btd6 ctteam",
    "area": "games",
    "feature": "btd6",
    "status": "in-progress",
    "summary": "Shows how this server's Contested Territory team is doing. Members with Manage Server can set the team.",
    "description": "Shows how this server's Contested Territory team is doing. Members with Manage Server can set the team.",
    "words": "View or set this server's CT team (paste the bracket group id / URL).",
    "usage": "!btd6 ctteam",
    "aliases": [],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "btd6 estimate",
    "area": "games",
    "feature": "btd6",
    "status": "in-progress",
    "summary": "Estimates whether a tower can beat a boss, or which towers work well against it.",
    "description": "Estimates whether a tower can beat a boss, or which towers work well against it.",
    "words": "Estimate a boss fight: <tower> vs <boss> [tier], or counters <boss>.",
    "usage": "!btd6 estimate",
    "aliases": [],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "btd6 events",
    "area": "games",
    "feature": "btd6",
    "status": "in-progress",
    "summary": "Shows live Bloons events and their leaderboards.",
    "description": "Shows live Bloons events and their leaderboards.",
    "words": "BTD6 live events, leaderboards, and data-source diagnostics.",
    "usage": "!btd6 events",
    "aliases": [],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "btd6 events event",
    "area": "games",
    "feature": "btd6",
    "status": "in-progress",
    "summary": "Shows one event, with the towers you may use.",
    "description": "Shows one event, with the towers you may use.",
    "words": "Show one specific BTD6 event with its tower restrictions.",
    "usage": "!btd6 events event",
    "aliases": [],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "btd6 events leaderboard",
    "area": "games",
    "feature": "btd6",
    "status": "in-progress",
    "summary": "Shows the top players of a race or boss event. The newest one, unless you pick another.",
    "description": "Shows the top players of a race or boss event. The newest one, unless you pick another.",
    "words": "Top-N race or boss leaderboard. No event_id = newest active.",
    "usage": "!btd6 events leaderboard",
    "aliases": [],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "btd6 events live",
    "area": "games",
    "feature": "btd6",
    "status": "in-progress",
    "summary": "Shows recent events: races, bosses, Contested Territory or odysseys.",
    "description": "Shows recent events: races, bosses, Contested Territory or odysseys.",
    "words": "Show recent live events for kind (race / boss / ct / odyssey / event).",
    "usage": "!btd6 events live",
    "aliases": [],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "btd6 hero",
    "area": "games",
    "feature": "btd6",
    "status": "in-progress",
    "summary": "Shows a hero: price, levels and abilities.",
    "description": "Shows a hero: price, levels and abilities.",
    "words": "The btd6 hero command.",
    "usage": "!btd6 hero",
    "aliases": [],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "btd6 income",
    "area": "games",
    "feature": "btd6",
    "status": "in-progress",
    "summary": "Shows how much money a round, or a range of rounds, gives.",
    "description": "Shows how much money a round, or a range of rounds, gives.",
    "words": "Verified cash per round — single round or an inclusive range.",
    "usage": "!btd6 income",
    "aliases": [],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "btd6 profile",
    "area": "games",
    "feature": "btd6",
    "status": "in-progress",
    "summary": "Shows your own Bloons stats. You enter your key in a private form.",
    "description": "Shows your own Bloons stats. You enter your key in a private form.",
    "words": "See your own BTD6 stats. Opens a private form for your key.",
    "usage": "!btd6 profile",
    "aliases": [],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "btd6 rbe",
    "area": "games",
    "feature": "btd6",
    "status": "in-progress",
    "summary": "Shows how many pops it takes to clear a round, or a range of rounds.",
    "description": "Shows how many pops it takes to clear a round, or a range of rounds.",
    "words": "RBE per round (base + freeplay-scaled) — single round or a range.",
    "usage": "!btd6 rbe",
    "aliases": [],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "btd6 relic",
    "area": "games",
    "feature": "btd6",
    "status": "in-progress",
    "summary": "Shows what a Contested Territory relic does and which tile it is on. Short names work too, like SMS.",
    "description": "Shows what a Contested Territory relic does and which tile it is on. Short names work too, like SMS.",
    "words": "CT relic effect + current tile (by name / abbrev e.g. SMS / alias).",
    "usage": "!btd6 relic",
    "aliases": [],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "btd6 round",
    "area": "games",
    "feature": "btd6",
    "status": "in-progress",
    "summary": "Shows what a round sends, or compares a range of rounds.",
    "description": "Shows what a round sends, or compares a range of rounds.",
    "words": "A single round's detail, or a values table across a round range.",
    "usage": "!btd6 round",
    "aliases": [],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "btd6 status",
    "area": "games",
    "feature": "btd6",
    "status": "in-progress",
    "summary": "Shows which Bloons data the bot has and how new it is.",
    "description": "Shows which Bloons data the bot has and how new it is.",
    "words": "The btd6 status command.",
    "usage": "!btd6 status",
    "aliases": [],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "btd6 strat",
    "area": "games",
    "feature": "btd6",
    "status": "in-progress",
    "summary": "Strategies from members: look, send in or review.",
    "description": "Strategies from members: look, send in or review.",
    "words": "BTD6 strategy memory (browse / submit / review).",
    "usage": "!btd6 strat",
    "aliases": [],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "btd6 strat browse",
    "area": "games",
    "feature": "btd6",
    "status": "in-progress",
    "summary": "Shows the strategies members have shared.",
    "description": "Shows the strategies members have shared.",
    "words": "Browse published BTD6 strategies.",
    "usage": "!btd6 strat browse",
    "aliases": [],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "btd6 strat mine",
    "area": "games",
    "feature": "btd6",
    "status": "in-progress",
    "summary": "Lists the strategies you sent in.",
    "description": "Lists the strategies you sent in.",
    "words": "List my own strategy submissions in this guild.",
    "usage": "!btd6 strat mine",
    "aliases": [],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "btd6 strat pending",
    "area": "games",
    "feature": "btd6",
    "status": "in-progress",
    "summary": "Lists strategies waiting for staff.",
    "description": "Lists strategies waiting for staff.",
    "words": "List pending strategy submissions with review buttons (staff-only).",
    "usage": "!btd6 strat pending",
    "aliases": [],
    "permissions": "Members with Manage Server",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "btd6 strat strategies",
    "area": "games",
    "feature": "btd6",
    "status": "in-progress",
    "summary": "Lists the strategies in this server.",
    "description": "Lists the strategies in this server.",
    "words": "List strategy memory entries available in this guild.",
    "usage": "!btd6 strat strategies",
    "aliases": [],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "btd6 strat strategy",
    "area": "games",
    "feature": "btd6",
    "status": "in-progress",
    "summary": "Shows one strategy in full.",
    "description": "Shows one strategy in full.",
    "words": "Show one strategy in detail.",
    "usage": "!btd6 strat strategy",
    "aliases": [],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "btd6 strat submit",
    "area": "games",
    "feature": "btd6",
    "status": "in-progress",
    "summary": "Send in your own strategy.",
    "description": "Send in your own strategy.",
    "words": "Open a strategy submission modal (slash-only on Discord).",
    "usage": "!btd6 strat submit",
    "aliases": [],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "btd6 tower",
    "area": "games",
    "feature": "btd6",
    "status": "in-progress",
    "summary": "Shows a tower: prices, upgrades and stats.",
    "description": "Shows a tower: prices, upgrades and stats.",
    "words": "The btd6 tower command.",
    "usage": "!btd6 tower",
    "aliases": [],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "build",
    "area": "games",
    "feature": "mining",
    "status": "in-progress",
    "summary": "Makes something from the materials you have. Without a name, it opens the crafting screen.",
    "description": "Makes something from the materials you have. Without a name, it opens the crafting screen.",
    "words": "Build / craft an item from recipes (one shared, atomic implementation).",
    "usage": "!build",
    "aliases": [
      "craft"
    ],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "buildable",
    "area": "games",
    "feature": "mining",
    "status": "in-progress",
    "summary": "Opens the crafting screen, with what you can make right now.",
    "description": "Opens the crafting screen, with what you can make right now.",
    "words": "Open the crafting screen, which starts with what you can make now.",
    "usage": "!buildable",
    "aliases": [],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "buildlist",
    "area": "games",
    "feature": "mining",
    "status": "in-progress",
    "summary": "Opens the crafting screen: everything you can make, and what it costs.",
    "description": "Opens the crafting screen: everything you can make, and what it costs.",
    "words": "Open the crafting screen: every recipe, by category.",
    "usage": "!buildlist",
    "aliases": [],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "bulkcreate",
    "area": "server",
    "feature": "channel",
    "status": "in-progress",
    "summary": "Makes several channels at once.",
    "description": "Makes several channels at once.",
    "words": "Create multiple channels.",
    "usage": "!bulkcreate <ch1> [ch2...] [category]",
    "aliases": [],
    "permissions": "Administrators",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "bulkdelete",
    "area": "server",
    "feature": "channel",
    "status": "in-progress",
    "summary": "Deletes several channels at once, by name or by a word in their name.",
    "description": "Deletes several channels at once, by name or by a word in their name.",
    "words": "Delete multiple channels.",
    "usage": "!bulkdelete <name|id> [name|id...] or <keyword>",
    "aliases": [],
    "permissions": "Administrators",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "buy",
    "area": "games",
    "feature": "mining",
    "status": "in-progress",
    "summary": "Buys mining gear with coins. For example: !buy iron sword.",
    "description": "Buys mining gear with coins. For example: !buy iron sword.",
    "words": "Buy gear with coins (e.g. !buy iron sword).",
    "usage": "!buy",
    "aliases": [],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [
      "!buy iron sword"
    ],
    "planned": []
  },
  {
    "name": "casino",
    "area": "games",
    "feature": "casino",
    "status": "finished",
    "summary": "Opens the card game menu, with poker.",
    "description": "Opens the card game menu, with poker.",
    "words": "Open the Casino hub — group card games like poker.",
    "usage": "!casino",
    "aliases": [],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "catch",
    "area": "games",
    "feature": "creature",
    "status": "in-progress",
    "summary": "Go into the wild and try to catch a creature.",
    "description": "Go into the wild and try to catch a creature.",
    "words": "Head into the wild to find and catch a creature.",
    "usage": "!catch",
    "aliases": [
      "hunt"
    ],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "cbattle",
    "area": "other",
    "feature": "creature_battle",
    "status": "finished",
    "summary": "Challenge a member to a creature battle. Levels are made equal, so your collection and the creature types decide.",
    "description": "Challenge a member to a creature battle. Levels are made equal, so your collection and the creature types decide.",
    "words": "Challenge another member to a level-normalized creature PvP battle.",
    "usage": "!cbattle",
    "aliases": [
      "creaturebattle"
    ],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "cbattletop",
    "area": "other",
    "feature": "creature_battle",
    "status": "finished",
    "summary": "Shows who has won the most creature battles here.",
    "description": "Shows who has won the most creature battles here.",
    "words": "Show this server's top creature-PvP trainers by wins.",
    "usage": "!cbattletop",
    "aliases": [
      "pvptop",
      "battletop"
    ],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "cbrecord",
    "area": "other",
    "feature": "creature_battle",
    "status": "finished",
    "summary": "Shows how many creature battles you or someone else won and lost.",
    "description": "Shows how many creature battles you or someone else won and lost.",
    "words": "Show your (or another trainer's) creature PvP win/loss record.",
    "usage": "!cbrecord",
    "aliases": [
      "battlerecord"
    ],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "chain",
    "area": "games",
    "feature": "chain",
    "status": "finished",
    "summary": "Shows the commands for word chains and word limits.",
    "description": "Shows the commands for word chains and word limits.",
    "words": "Manage message chains and word limits in your server.",
    "usage": "!chain",
    "aliases": [],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "chain create",
    "area": "games",
    "feature": "chain",
    "status": "finished",
    "summary": "Starts a word chain: only the word you choose may be posted in that channel.",
    "description": "Starts a word chain: only the word you choose may be posted in that channel.",
    "words": "Create a chain in a specified channel or the current channel if none is provided.",
    "usage": "!chain create",
    "aliases": [],
    "permissions": "Administrators",
    "cooldown": null,
    "examples": [
      "!chain create [channel] <word>"
    ],
    "planned": []
  },
  {
    "name": "chain delete",
    "area": "games",
    "feature": "chain",
    "status": "finished",
    "summary": "Stops the word chain in a channel.",
    "description": "Stops the word chain in a channel.",
    "words": "Delete a chain from a specified channel or the current channel if none is provided.",
    "usage": "!chain delete",
    "aliases": [],
    "permissions": "Administrators",
    "cooldown": null,
    "examples": [
      "!chain delete [channel]"
    ],
    "planned": []
  },
  {
    "name": "chain list",
    "area": "games",
    "feature": "chain",
    "status": "finished",
    "summary": "Shows all word chains and word limits in the server.",
    "description": "Shows all word chains and word limits in the server.",
    "words": "List all active chains and word limits in the server.",
    "usage": "!chain list",
    "aliases": [],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [
      "!chain list"
    ],
    "planned": []
  },
  {
    "name": "chain removelimit",
    "area": "games",
    "feature": "chain",
    "status": "finished",
    "summary": "Removes the word limit from a channel.",
    "description": "Removes the word limit from a channel.",
    "words": "Remove the word limit from a specified channel or the current channel if none is provided.",
    "usage": "!chain removelimit",
    "aliases": [],
    "permissions": "Administrators",
    "cooldown": null,
    "examples": [
      "!chain removelimit [channel]"
    ],
    "planned": []
  },
  {
    "name": "chain setlimit",
    "area": "games",
    "feature": "chain",
    "status": "finished",
    "summary": "Sets how many words a message in a channel may have. Longer messages are deleted.",
    "description": "Sets how many words a message in a channel may have. Longer messages are deleted.",
    "words": "Set a word limit in a specified channel or the current channel if none is provided.",
    "usage": "!chain setlimit",
    "aliases": [],
    "permissions": "Administrators",
    "cooldown": null,
    "examples": [
      "!chain setlimit [channel] <number>"
    ],
    "planned": []
  },
  {
    "name": "chainmenu",
    "area": "games",
    "feature": "chain",
    "status": "finished",
    "summary": "Opens the menu for word chains.",
    "description": "Opens the menu for word chains.",
    "words": "Open the interactive chain management panel.",
    "usage": "!chainmenu",
    "aliases": [
      "wordchain"
    ],
    "permissions": "Administrators",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "channelinfo",
    "area": "server",
    "feature": "channel",
    "status": "in-progress",
    "summary": "Shows the details of a channel.",
    "description": "Shows the details of a channel.",
    "words": "Channel details.",
    "usage": "!channelinfo <name|id>",
    "aliases": [],
    "permissions": "Administrators",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "channelmenu",
    "area": "server",
    "feature": "channel",
    "status": "in-progress",
    "summary": "Opens the menu for channels.",
    "description": "Opens the menu for channels.",
    "words": "Open the interactive channel management panel.",
    "usage": "!channelmenu",
    "aliases": [],
    "permissions": "Administrators",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "character",
    "area": "games",
    "feature": "mining",
    "status": "in-progress",
    "summary": "Shows your character, level, gear, stats and deeds.",
    "description": "Shows your character, level, gear, stats and deeds.",
    "words": "Show your character, location, stats and deeds.",
    "usage": "!character",
    "aliases": [
      "char"
    ],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "characters",
    "area": "games",
    "feature": "mining",
    "status": "in-progress",
    "summary": "Choose who you are: Warrior, Scout, Mage, Healer or Wanderer.",
    "description": "Choose who you are: Warrior, Scout, Mage, Healer or Wanderer.",
    "words": "",
    "usage": "!characters",
    "aliases": [
      "heroes"
    ],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "chop",
    "area": "games",
    "feature": "mining",
    "status": "in-progress",
    "summary": "Chops wood. With an axe you get twice as much.",
    "description": "Chops wood. With an axe you get twice as much.",
    "words": "Chop wood. If you have an 'axe', you'll collect double.",
    "usage": "!chop",
    "aliases": [],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "cleanup",
    "area": "server",
    "feature": "cleanup",
    "status": "finished",
    "summary": "Opens everything for cleaning up messages.",
    "description": "Opens everything for cleaning up messages.",
    "words": "Open the Cleanup hub panel — overview + routing to subviews.",
    "usage": "!cleanup",
    "aliases": [],
    "permissions": "Administrators",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "cleanuphistory",
    "area": "server",
    "feature": "cleanup",
    "status": "finished",
    "summary": "Deletes messages of one kind from this channel, such as spam, links, attachments, old commands or messages with a certain word.",
    "description": "Deletes messages of one kind from this channel, such as spam, links, attachments, old commands or messages with a certain word.",
    "words": "Clean channel history by keyword, commands, prohibited words, spam, embeds, links, or attachments.",
    "usage": "!cleanuphistory",
    "aliases": [],
    "permissions": "Members with Manage Messages",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "clear",
    "area": "members",
    "feature": "utility",
    "status": "finished",
    "summary": "Deletes the latest messages in this channel, up to 100. Without a number, it deletes 5.",
    "description": "Deletes the latest messages in this channel, up to 100. Without a number, it deletes 5.",
    "words": "Purge messages. Max 100.",
    "usage": "!clear",
    "aliases": [
      "purge"
    ],
    "permissions": "Members with Manage Messages",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "clearwarnings",
    "area": "server",
    "feature": "moderation",
    "status": "in-progress",
    "summary": "Removes all warnings of a member.",
    "description": "Removes all warnings of a member.",
    "words": "Clear all warnings for a member.",
    "usage": "!clearwarnings",
    "aliases": [],
    "permissions": "Moderators",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "clone",
    "area": "server",
    "feature": "channel",
    "status": "in-progress",
    "summary": "Copies a channel under a new name.",
    "description": "Copies a channel under a new name.",
    "words": "Clone a channel.",
    "usage": "!clone <name|id> <new_name>",
    "aliases": [],
    "permissions": "Administrators",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "community",
    "area": "members",
    "feature": "community",
    "status": "in-progress",
    "summary": "Opens the community menu: levels, roles and activities.",
    "description": "Opens the community menu: levels, roles and activities.",
    "words": "Open the Community hub — XP, Roles, and community activities.",
    "usage": "!community",
    "aliases": [],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "cook",
    "area": "games",
    "feature": "mining",
    "status": "in-progress",
    "summary": "Cooks a fish you caught, to get mining energy back. You need a campfire. For example: !cook 3 minnow.",
    "description": "Cooks a fish you caught, to get mining energy back. You need a campfire. For example: !cook 3 minnow.",
    "words": "Cook a caught fish into food at your campfire (refills mining energy).",
    "usage": "!cook",
    "aliases": [],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [
      "!cook <fish>",
      "!cook <amount> <fish>",
      "!cook 3 minnow"
    ],
    "planned": []
  },
  {
    "name": "count_info",
    "area": "games",
    "feature": "counting",
    "status": "finished",
    "summary": "Shows the current number and the settings of a counting game.",
    "description": "Shows the current number and the settings of a counting game.",
    "words": "Displays the current count and configuration.",
    "usage": "!count_info",
    "aliases": [
      "ci"
    ],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "count_refresh",
    "area": "games",
    "feature": "counting",
    "status": "finished",
    "summary": "Restarts every counting game in the server, and gives the channels the right name.",
    "description": "Restarts every counting game in the server, and gives the channels the right name.",
    "words": "Reset EVERY counting channel here and rename each to match its mode.",
    "usage": "!count_refresh",
    "aliases": [
      "reset_all_counts",
      "crf"
    ],
    "permissions": "Staff",
    "cooldown": null,
    "examples": [
      "!start_match"
    ],
    "planned": []
  },
  {
    "name": "count_rules",
    "area": "games",
    "feature": "counting",
    "status": "finished",
    "summary": "Explains the rules of the counting game.",
    "description": "Explains the rules of the counting game.",
    "words": "Displays the counting game rules.",
    "usage": "!count_rules",
    "aliases": [
      "cr"
    ],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "counterpreset",
    "area": "members",
    "feature": "counters",
    "status": "in-progress",
    "summary": "Picks a ready-made style for the member count channels. Without a name, you see the styles.",
    "description": "Picks a ready-made style for the member count channels. Without a name, you see the styles.",
    "words": "Apply a curated counter name-template preset (sets all three templates at once). Run without a name to list the presets.",
    "usage": "!counterpreset",
    "aliases": [],
    "permissions": "Members with Manage Server",
    "cooldown": null,
    "examples": [
      "!settings"
    ],
    "planned": []
  },
  {
    "name": "counters",
    "area": "members",
    "feature": "counters",
    "status": "in-progress",
    "summary": "Shows the member count channels and how they are set.",
    "description": "Shows the member count channels and how they are set.",
    "words": "Show the current server-counter channels for this server.",
    "usage": "!counters",
    "aliases": [],
    "permissions": "Members with Manage Server",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "countingmenu",
    "area": "games",
    "feature": "counting",
    "status": "finished",
    "summary": "Opens the menu for counting games.",
    "description": "Opens the menu for counting games.",
    "words": "Open the interactive counting game management panel.",
    "usage": "!countingmenu",
    "aliases": [
      "cm",
      "counting"
    ],
    "permissions": "Staff",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "counttop",
    "area": "games",
    "feature": "counting",
    "status": "finished",
    "summary": "Shows who has counted right most often.",
    "description": "Shows who has counted right most often.",
    "words": "Show the counting leaderboard — who has landed the most correct counts.",
    "usage": "!counttop",
    "aliases": [
      "ct",
      "counting_top"
    ],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "craftbait",
    "area": "games",
    "feature": "fishing",
    "status": "in-progress",
    "summary": "Makes bait from small fish you caught. For example: !craftbait worm.",
    "description": "Makes bait from small fish you caught. For example: !craftbait worm.",
    "words": "Craft bait from small caught fish — closes the catch→bait loop.",
    "usage": "!craftbait",
    "aliases": [
      "baitcraft"
    ],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [
      "!craftbait worm"
    ],
    "planned": []
  },
  {
    "name": "craftcharm",
    "area": "games",
    "feature": "fishing",
    "status": "in-progress",
    "summary": "Makes a lucky charm for fishing from fish you caught, instead of paying coins.",
    "description": "Makes a lucky charm for fishing from fish you caught, instead of paying coins.",
    "words": "Craft a fishing charm from caught fish — the non-coin earn path.",
    "usage": "!craftcharm",
    "aliases": [
      "charmcraft"
    ],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [
      "!craftcharm fishing charm",
      "!gear"
    ],
    "planned": []
  },
  {
    "name": "craftcurio",
    "area": "games",
    "feature": "fishing",
    "status": "in-progress",
    "summary": "Makes a decoration from coral for your collection.",
    "description": "Makes a decoration from coral for your collection.",
    "words": "Carve a cosmetic curio from coral — the deepwater rare-material sink.",
    "usage": "!craftcurio",
    "aliases": [
      "carve",
      "curiocraft"
    ],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [
      "!sail",
      "!craftcurio coral idol",
      "!curios"
    ],
    "planned": []
  },
  {
    "name": "craftpearl",
    "area": "games",
    "feature": "fishing",
    "status": "in-progress",
    "summary": "Makes the best bait, the Royal Feast, from pearls.",
    "description": "Makes the best bait, the Royal Feast, from pearls.",
    "words": "Spend pearls to craft the premium bait — the rare-material sink.",
    "usage": "!craftpearl",
    "aliases": [
      "pearlcraft"
    ],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [
      "!craftpearl feast",
      "!bait"
    ],
    "planned": []
  },
  {
    "name": "craftrod",
    "area": "games",
    "feature": "fishing",
    "status": "in-progress",
    "summary": "Makes the next better fishing rod from fish you caught, instead of paying coins.",
    "description": "Makes the next better fishing rod from fish you caught, instead of paying coins.",
    "words": "Craft the next rod up the ladder from caught fish — the non-coin path.",
    "usage": "!craftrod",
    "aliases": [
      "rodcraft"
    ],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [
      "!craftcharm",
      "!rod"
    ],
    "planned": []
  },
  {
    "name": "create",
    "area": "server",
    "feature": "channel",
    "status": "in-progress",
    "summary": "Makes a channel, and sets whether a role can see it.",
    "description": "Makes a channel, and sets whether a role can see it.",
    "words": "Create a channel with role access.",
    "usage": "!create <name> <@role> <True/False> [category]",
    "aliases": [],
    "permissions": "Administrators",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "createrole",
    "area": "server",
    "feature": "role",
    "status": "in-progress",
    "summary": "Makes a new role. The menu in !roles can do this too.",
    "description": "Makes a new role. The menu in !roles can do this too.",
    "words": "Create a role (use !roles → Create instead).",
    "usage": "!createrole",
    "aliases": [],
    "permissions": "Members with Manage Roles",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "creatures",
    "area": "games",
    "feature": "creature",
    "status": "in-progress",
    "summary": "Opens the creatures menu: catch, look at your collection, battle.",
    "description": "Opens the creatures menu: catch, look at your collection, battle.",
    "words": "Open the interactive Creatures panel — catch, browse your dex, battle.",
    "usage": "!creatures",
    "aliases": [
      "creaturemenu",
      "pets"
    ],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "curios",
    "area": "games",
    "feature": "fishing",
    "status": "in-progress",
    "summary": "Shows your coral decorations and how much coral you have.",
    "description": "Shows your coral decorations and how much coral you have.",
    "words": "Show the coral-carving collection + your coral and craft progress.",
    "usage": "!curios",
    "aliases": [
      "curio",
      "carvings"
    ],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [
      "!sail",
      "!craftcurio <name>"
    ],
    "planned": []
  },
  {
    "name": "daily",
    "area": "members",
    "feature": "economy",
    "status": "in-progress",
    "summary": "Collect your daily reward. Come back every day for better chances.",
    "description": "Collect your daily reward. Come back every day for better chances.",
    "words": "Claim your daily reward. Higher streaks unlock better odds!",
    "usage": "!daily",
    "aliases": [],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "del",
    "area": "server",
    "feature": "channel",
    "status": "in-progress",
    "summary": "Deletes a channel.",
    "description": "Deletes a channel.",
    "words": "Delete a specific channel.",
    "usage": "!del <name|id>",
    "aliases": [],
    "permissions": "Administrators",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "deleterole",
    "area": "server",
    "feature": "role",
    "status": "in-progress",
    "summary": "Deletes a role.",
    "description": "Deletes a role.",
    "words": "Delete a role by name or mention.",
    "usage": "!deleterole",
    "aliases": [],
    "permissions": "Members with Manage Roles",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "descend",
    "area": "games",
    "feature": "mining",
    "status": "in-progress",
    "summary": "Goes one level deeper into the mine. For deeper levels you need a better light.",
    "description": "Goes one level deeper into the mine. For deeper levels you need a better light.",
    "words": "Descend one mining band deeper (gated by your equipped light).",
    "usage": "!descend",
    "aliases": [],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "dex",
    "area": "games",
    "feature": "creature",
    "status": "in-progress",
    "summary": "Shows every creature you have caught.",
    "description": "Shows every creature you have caught.",
    "words": "Show your creature collection — every creature you've caught.",
    "usage": "!dex",
    "aliases": [
      "collection"
    ],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "dextop",
    "area": "games",
    "feature": "creature",
    "status": "in-progress",
    "summary": "Shows who has caught the most creatures here.",
    "description": "Shows who has caught the most creatures here.",
    "words": "Show this server's top collectors by total creatures caught.",
    "usage": "!dextop",
    "aliases": [
      "topcatchers"
    ],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "dm_challenge",
    "area": "games",
    "feature": "deathmatch",
    "status": "finished",
    "summary": "Challenge a member to a duel. Without a name, the menu opens, where you can also fight the bot or start an endless run.",
    "description": "Challenge a member to a duel. Without a name, the menu opens, where you can also fight the bot or start an endless run.",
    "words": "Challenge another user to a deathmatch duel (no user: open the panel).",
    "usage": "!dm_challenge",
    "aliases": [
      "deathmatch",
      "challenge",
      "dm"
    ],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "dm_help",
    "area": "games",
    "feature": "deathmatch",
    "status": "finished",
    "summary": "Explains how a duel works.",
    "description": "Explains how a duel works.",
    "words": "Display help information for Deathmatch commands.",
    "usage": "!dm_help",
    "aliases": [
      "deathmatch_help"
    ],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "dock",
    "area": "games",
    "feature": "fishing",
    "status": "in-progress",
    "summary": "Build a Dock, so fish bite faster. Costs coral and wood.",
    "description": "Build a Dock, so fish bite faster. Costs coral and wood.",
    "words": "Build a Dock — the cheap coral+wood structure that makes fish bite faster.",
    "usage": "!dock",
    "aliases": [
      "pier",
      "fishingdock"
    ],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [
      "!sail",
      "!tidepool"
    ],
    "planned": []
  },
  {
    "name": "economy",
    "area": "members",
    "feature": "economy",
    "status": "in-progress",
    "summary": "Opens the coin menu: daily, work, shop and balance.",
    "description": "Opens the coin menu: daily, work, shop and balance.",
    "words": "Open the Economy hub (daily, work, shop, balance).",
    "usage": "/economy",
    "aliases": [],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "economymenu",
    "area": "members",
    "feature": "economy",
    "status": "in-progress",
    "summary": "Opens the coin menu.",
    "description": "Opens the coin menu.",
    "words": "Open the interactive economy control panel.",
    "usage": "!economymenu",
    "aliases": [
      "economy"
    ],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "eightball",
    "area": "members",
    "feature": "general",
    "status": "finished",
    "summary": "Ask the Magic 8-Ball a question with yes or no as the answer.",
    "description": "Ask the Magic 8-Ball a question with yes or no as the answer.",
    "words": "Ask the Magic 8-Ball a yes/no question.",
    "usage": "!eightball",
    "aliases": [
      "8ball"
    ],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "end_match",
    "area": "games",
    "feature": "counting",
    "status": "finished",
    "summary": "Ends a counting game and deletes its channel.",
    "description": "Ends a counting game and deletes its channel.",
    "words": "Ends the counting match in the specified channel and deletes the channel.",
    "usage": "!end_match",
    "aliases": [
      "em"
    ],
    "permissions": "Staff",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "equip",
    "area": "games",
    "feature": "mining",
    "status": "in-progress",
    "summary": "Puts on a tool, light or charm, so it starts helping you. For example: !equip iron pickaxe.",
    "description": "Puts on a tool, light or charm, so it starts helping you. For example: !equip iron pickaxe.",
    "words": "Equip a tool, light, or charm so its stats apply to your character.",
    "usage": "!equip",
    "aliases": [],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "evt",
    "area": "server",
    "feature": "channel",
    "status": "in-progress",
    "summary": "Makes or deletes a channel for an event.",
    "description": "Makes or deletes a channel for an event.",
    "words": "Create or delete an event channel.",
    "usage": "!evt <name|id> <create/delete>",
    "aliases": [],
    "permissions": "Administrators",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "explore",
    "area": "games",
    "feature": "mining",
    "status": "in-progress",
    "summary": "Look around in the mine. You may find something, or something may happen to you.",
    "description": "Look around in the mine. You may find something, or something may happen to you.",
    "words": "Discover random events or items (driven by your gear and depth).",
    "usage": "!explore",
    "aliases": [],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "fact",
    "area": "members",
    "feature": "general",
    "status": "finished",
    "summary": "Tells a random fact.",
    "description": "Tells a random fact.",
    "words": "Sends a random interesting fact.",
    "usage": "!fact",
    "aliases": [],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "farm",
    "area": "games",
    "feature": "farm",
    "status": "finished",
    "summary": "Opens your chicken farm: collect eggs, buy hens and make the coop bigger.",
    "description": "Opens your chicken farm: collect eggs, buy hens and make the coop bigger.",
    "words": "Open your idle chicken farm — collect eggs, grow your flock and coop.",
    "usage": "!farm",
    "aliases": [
      "chickenfarm",
      "coop"
    ],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "fastmine",
    "area": "games",
    "feature": "mining",
    "status": "in-progress",
    "summary": "Mines once straight away, without buttons.",
    "description": "Mines once straight away, without buttons.",
    "words": "One quick mining swing — no buttons (the old !fastmine, reborn).",
    "usage": "!fastmine",
    "aliases": [],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "fish",
    "area": "games",
    "feature": "fishing",
    "status": "in-progress",
    "summary": "Cast your line, wait for a bite and reel it in before the fish gets away.",
    "description": "Cast your line, wait for a bite and reel it in before the fish gets away.",
    "words": "Cast a line — wait for the bite, then reel it in before it gets away.",
    "usage": "!fish",
    "aliases": [],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "fishery",
    "area": "games",
    "feature": "fishing",
    "status": "in-progress",
    "summary": "Build a Fishery, so you catch two fish at once more often. Costs coral and wood.",
    "description": "Build a Fishery, so you catch two fish at once more often. Costs coral and wood.",
    "words": "Build a Fishery — the coral+wood structure that lands more double catches.",
    "usage": "!fishery",
    "aliases": [
      "hatchery",
      "fishfarm"
    ],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [
      "!sail",
      "!tidepool",
      "!dock",
      "!boathouse"
    ],
    "planned": []
  },
  {
    "name": "fishing",
    "area": "games",
    "feature": "fishing",
    "status": "in-progress",
    "summary": "Opens the fishing menu: cast, improve your rod and see your collection.",
    "description": "Opens the fishing menu: cast, improve your rod and see your collection.",
    "words": "Open the interactive fishing menu — cast, upgrade your rod, browse the dex.",
    "usage": "!fishing",
    "aliases": [
      "fishmenu"
    ],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "fishlog",
    "area": "games",
    "feature": "fishing",
    "status": "in-progress",
    "summary": "Shows every kind of fish you have caught.",
    "description": "Shows every kind of fish you have caught.",
    "words": "Show your fishing collection — every species you've caught.",
    "usage": "!fishlog",
    "aliases": [
      "fishdex"
    ],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "fishtop",
    "area": "games",
    "feature": "fishing",
    "status": "in-progress",
    "summary": "Shows who has caught the most fish here.",
    "description": "Shows who has caught the most fish here.",
    "words": "Show this server's top anglers by total fish caught.",
    "usage": "!fishtop",
    "aliases": [
      "topfishers"
    ],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "flip",
    "area": "members",
    "feature": "general",
    "status": "finished",
    "summary": "Flips a coin.",
    "description": "Flips a coin.",
    "words": "Flip a coin.",
    "usage": "!flip",
    "aliases": [
      "coinflip"
    ],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "forecast",
    "area": "games",
    "feature": "fishing",
    "status": "in-progress",
    "summary": "Shows today's fishing weather and what it does to your catch. It is the same for everyone.",
    "description": "Shows today's fishing weather and what it does to your catch. It is the same for everyone.",
    "words": "Show today's fishing forecast — the date-seeded weather everyone shares.",
    "usage": "!forecast",
    "aliases": [
      "fishforecast",
      "fishingweather"
    ],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "forge",
    "area": "games",
    "feature": "mining",
    "status": "in-progress",
    "summary": "Opens the Forge. Build it to make better gear.",
    "description": "Opens the Forge. Build it to make better gear.",
    "words": "Open the Forge — build it to unlock higher-tier gear crafting.",
    "usage": "!forge",
    "aliases": [],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "games",
    "area": "games",
    "feature": "games",
    "status": "in-progress",
    "summary": "Opens the menu with all games.",
    "description": "Opens the menu with all games.",
    "words": "Open the Games hub — competitive games and channel activities.",
    "usage": "!games",
    "aliases": [],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "gear",
    "area": "games",
    "feature": "mining",
    "status": "in-progress",
    "summary": "Shows the gear you wear, how worn it is and what it does for you.",
    "description": "Shows the gear you wear, how worn it is and what it does for you.",
    "words": "Show your equipped gear, its condition, and the stats it grants.",
    "usage": "!gear",
    "aliases": [],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "generalmenu",
    "area": "members",
    "feature": "general",
    "status": "finished",
    "summary": "Opens the menu with general commands.",
    "description": "Opens the menu with general commands.",
    "words": "Open the interactive General panel.",
    "usage": "!generalmenu",
    "aliases": [
      "gmenu"
    ],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "giveaway",
    "area": "other",
    "feature": "giveaway_commands_mixin",
    "status": "finished",
    "summary": "Shows the running giveaways and how to start one.",
    "description": "Shows the running giveaways and how to start one.",
    "words": "Running giveaways, and how to start one.",
    "usage": "!giveaway",
    "aliases": [],
    "permissions": "Members with Manage Channels",
    "cooldown": null,
    "examples": [
      "!giveaway"
    ],
    "planned": []
  },
  {
    "name": "giveaway cancel",
    "area": "other",
    "feature": "giveaway_commands_mixin",
    "status": "finished",
    "summary": "Stops a giveaway. Nobody wins.",
    "description": "Stops a giveaway. Nobody wins.",
    "words": "Cancel a giveaway — nobody wins.",
    "usage": "!giveaway cancel <id>",
    "aliases": [],
    "permissions": "Members with Manage Channels",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "giveaway end",
    "area": "other",
    "feature": "giveaway_commands_mixin",
    "status": "finished",
    "summary": "Ends a giveaway now and draws the winners.",
    "description": "Ends a giveaway now and draws the winners.",
    "words": "End a giveaway now and draw.",
    "usage": "!giveaway end <id>",
    "aliases": [],
    "permissions": "Members with Manage Channels",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "giveaway list",
    "area": "other",
    "feature": "giveaway_commands_mixin",
    "status": "finished",
    "summary": "Shows the running giveaways.",
    "description": "Shows the running giveaways.",
    "words": "The running giveaways.",
    "usage": "!giveaway list",
    "aliases": [],
    "permissions": "Members with Manage Channels",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "giveaway reroll",
    "area": "other",
    "feature": "giveaway_commands_mixin",
    "status": "finished",
    "summary": "Draws new winners for a giveaway.",
    "description": "Draws new winners for a giveaway.",
    "words": "Draw new winners.",
    "usage": "!giveaway reroll <id> [winners]",
    "aliases": [],
    "permissions": "Members with Manage Channels",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "giveaway start",
    "area": "other",
    "feature": "giveaway_commands_mixin",
    "status": "finished",
    "summary": "Starts a giveaway in this channel.",
    "description": "Starts a giveaway in this channel.",
    "words": "Start a giveaway here.",
    "usage": "!giveaway start <duration> [winners] <prize>",
    "aliases": [],
    "permissions": "Members with Manage Channels",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "givexp",
    "area": "members",
    "feature": "xp",
    "status": "finished",
    "summary": "Gives XP to a member.",
    "description": "Gives XP to a member.",
    "words": "Give XP to a user (admin only).",
    "usage": "!givexp",
    "aliases": [],
    "permissions": "Administrators",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "greet",
    "area": "members",
    "feature": "general",
    "status": "finished",
    "summary": "The bot says hello to you.",
    "description": "The bot says hello to you.",
    "words": "Greets you with a random greeting.",
    "usage": "!greet",
    "aliases": [],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "guide",
    "area": "members",
    "feature": "help",
    "status": "finished",
    "summary": "Shows how the bot works, step by step, and handy commands.",
    "description": "Shows how the bot works, step by step, and handy commands.",
    "words": "How the bot works, from start to finish, and handy commands.",
    "usage": "!guide",
    "aliases": [
      "guides",
      "cheatsheet"
    ],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "help",
    "area": "members",
    "feature": "help",
    "status": "finished",
    "summary": "Shows what the bot can do. Add what you want, like: !help block a word.",
    "description": "Shows what the bot can do. Add what you want, like: !help block a word.",
    "words": "Shows what the bot can do. Add what you want, like: block a word.",
    "usage": "!help",
    "aliases": [
      "hilfe"
    ],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "home",
    "area": "games",
    "feature": "mining",
    "status": "in-progress",
    "summary": "Opens your Home. Build it to give your character card your own style.",
    "description": "Opens your Home. Build it to give your character card your own style.",
    "words": "Open the Home — build it to personalize your Character card.",
    "usage": "!home",
    "aliases": [],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "imagemod",
    "area": "server",
    "feature": "image_moderation",
    "status": "in-progress",
    "summary": "Shows how the picture check is set, with buttons to change or test it.",
    "description": "Shows how the picture check is set, with buttons to change or test it.",
    "words": "Show the current image-moderation policy for this server.",
    "usage": "!imagemod",
    "aliases": [],
    "permissions": "Members with Manage Server",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "imagine",
    "area": "ai",
    "feature": "ai",
    "status": "in-progress",
    "summary": "Generate an image using Quick or Quality.",
    "description": "Generate an image using Quick or Quality.",
    "words": "",
    "usage": "/imagine",
    "aliases": [],
    "permissions": "Administrators",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "imagine quality",
    "area": "ai",
    "feature": "ai",
    "status": "in-progress",
    "summary": "Generate a FLUX.2 Klein quality image.",
    "description": "Generate a FLUX.2 Klein quality image.",
    "words": "",
    "usage": "/imagine quality",
    "aliases": [],
    "permissions": "Administrators",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "imagine quick",
    "area": "ai",
    "feature": "ai",
    "status": "in-progress",
    "summary": "Generate a quick FLUX.1 Schnell image.",
    "description": "Generate a quick FLUX.1 Schnell image.",
    "words": "",
    "usage": "/imagine quick",
    "aliases": [],
    "permissions": "Administrators",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "imagine usage",
    "area": "ai",
    "feature": "ai",
    "status": "in-progress",
    "summary": "Check your own image allowance for today.",
    "description": "Check your own image allowance for today.",
    "words": "",
    "usage": "/imagine usage",
    "aliases": [],
    "permissions": "Administrators",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "info",
    "area": "members",
    "feature": "utility",
    "status": "finished",
    "summary": "Shows information about the server or a member.",
    "description": "Shows information about the server or a member.",
    "words": "Show server or user info.",
    "usage": "!info [server|user] [@mention]",
    "aliases": [],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "inventory",
    "area": "members",
    "feature": "inventory",
    "status": "in-progress",
    "summary": "Shows everything you own.",
    "description": "Shows everything you own.",
    "words": "Show your own inventory in this channel.",
    "usage": "!inventory",
    "aliases": [
      "inv"
    ],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "invite",
    "area": "members",
    "feature": "utility",
    "status": "finished",
    "summary": "Makes an invite link that works once.",
    "description": "Makes an invite link that works once.",
    "words": "Generate a one-use server invite.",
    "usage": "!invite",
    "aliases": [],
    "permissions": "Members who may make invites",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "joblist",
    "area": "members",
    "feature": "economy",
    "status": "in-progress",
    "summary": "Shows all jobs, what you need for them and how good you are at each.",
    "description": "Shows all jobs, what you need for them and how good you are at each.",
    "words": "Show all jobs, requirements, and your mastery for each.",
    "usage": "!joblist",
    "aliases": [
      "jobs"
    ],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "joke",
    "area": "members",
    "feature": "general",
    "status": "finished",
    "summary": "Tells a random joke.",
    "description": "Tells a random joke.",
    "words": "Sends a random joke.",
    "usage": "!joke",
    "aliases": [],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "karma",
    "area": "members",
    "feature": "karma",
    "status": "in-progress",
    "summary": "Shows how many thank-you points you or another member has.",
    "description": "Shows how many thank-you points you or another member has.",
    "words": "Show a member's karma standing.",
    "usage": "!karma [@user]",
    "aliases": [],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "karma add",
    "area": "members",
    "feature": "karma",
    "status": "in-progress",
    "summary": "Gives a member a thank-you point, just like !thanks.",
    "description": "Gives a member a thank-you point, just like !thanks.",
    "words": "Give a karma point.",
    "usage": "!karma add @user [reason]",
    "aliases": [],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [
      "!karma add @user [reason]"
    ],
    "planned": []
  },
  {
    "name": "kick",
    "area": "server",
    "feature": "moderation",
    "status": "in-progress",
    "summary": "Removes a member from the server. They can come back with a new invite.",
    "description": "Removes a member from the server. They can come back with a new invite.",
    "words": "Kick a member from the server.",
    "usage": "!kick",
    "aliases": [],
    "permissions": "Moderators",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "leaderboard",
    "area": "members",
    "feature": "leaderboard",
    "status": "in-progress",
    "summary": "Shows who is on top, this week, this month or ever. Pick messages, jobs, a game or the quiz.",
    "description": "Shows who is on top, this week, this month or ever. Pick messages, jobs, a game or the quiz.",
    "words": "Show who leads.",
    "usage": "!leaderboard [fishing|quiz|jobs|messages|…] [week|month]",
    "aliases": [
      "lb",
      "rankings",
      "minelb",
      "miningleaderboard",
      "fishlb",
      "dm_leaderboard",
      "dm_lb",
      "rpslb",
      "farmlb",
      "countlb",
      "counting_leaderboard"
    ],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "list",
    "area": "server",
    "feature": "channel",
    "status": "in-progress",
    "summary": "Shows all categories and channels.",
    "description": "Shows all categories and channels.",
    "words": "List all categories and channels, including uncategorized.",
    "usage": "!list",
    "aliases": [],
    "permissions": "Administrators",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "listreactroles",
    "area": "server",
    "feature": "role",
    "status": "in-progress",
    "summary": "Shows all messages where members get a role by reacting.",
    "description": "Shows all messages where members get a role by reacting.",
    "words": "List all active reaction roles in this server.",
    "usage": "!listreactroles",
    "aliases": [],
    "permissions": "Members with Manage Roles",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "loadout",
    "area": "games",
    "feature": "mining",
    "status": "in-progress",
    "summary": "Saves sets of gear, so you can change everything at once. For example: !loadout save fishing.",
    "description": "Saves sets of gear, so you can change everything at once. For example: !loadout save fishing.",
    "words": "Save / swap named gear loadouts (e.g. mining, combat, fishing).",
    "usage": "!loadout",
    "aliases": [
      "loadouts"
    ],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [
      "!loadout save <name>",
      "!loadout <name>",
      "!loadout apply <name>",
      "!loadout list",
      "!loadout delete <name>"
    ],
    "planned": []
  },
  {
    "name": "lock",
    "area": "server",
    "feature": "channel",
    "status": "in-progress",
    "summary": "Closes a channel: members can read, but not write.",
    "description": "Closes a channel: members can read, but not write.",
    "words": "Lock a channel.",
    "usage": "!lock <name|id>",
    "aliases": [],
    "permissions": "Administrators",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "logging",
    "area": "server",
    "feature": "logging",
    "status": "in-progress",
    "summary": "Opens the menu for the logs.",
    "description": "Opens the menu for the logs.",
    "words": "Open the logging admin panel.",
    "usage": "!logging",
    "aliases": [],
    "permissions": "Administrators",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "logging create",
    "area": "server",
    "feature": "logging",
    "status": "in-progress",
    "summary": "Makes a new log channel. You see it first and then confirm.",
    "description": "Makes a new log channel. You see it first and then confirm.",
    "words": "Make a new channel for one kind of log.",
    "usage": "!logging create",
    "aliases": [],
    "permissions": "Administrators",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "logging routes",
    "area": "server",
    "feature": "logging",
    "status": "in-progress",
    "summary": "Shows which kind of log goes to which channel, with buttons to change it.",
    "description": "Shows which kind of log goes to which channel, with buttons to change it.",
    "words": "Show which log goes to which channel, and change it.",
    "usage": "!logging routes",
    "aliases": [],
    "permissions": "Administrators",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "logging set",
    "area": "server",
    "feature": "logging",
    "status": "in-progress",
    "summary": "Picks the channel for one kind of log.",
    "description": "Picks the channel for one kind of log.",
    "words": "Pick the channel for one kind of log, such as mod or cleanup.",
    "usage": "!logging set",
    "aliases": [],
    "permissions": "Administrators",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "logging status",
    "area": "server",
    "feature": "logging",
    "status": "in-progress",
    "summary": "Shows what is written down, and where.",
    "description": "Shows what is written down, and where.",
    "words": "Show whether logging is on and which channels it uses.",
    "usage": "!logging status",
    "aliases": [],
    "permissions": "Administrators",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "logging test",
    "area": "server",
    "feature": "logging",
    "status": "in-progress",
    "summary": "Sends a test message to the log channel.",
    "description": "Sends a test message to the log channel.",
    "words": "Post a test message in your log channel.",
    "usage": "!logging test",
    "aliases": [],
    "permissions": "Administrators",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "market",
    "area": "games",
    "feature": "mining",
    "status": "in-progress",
    "summary": "Shows what you can sell and which mining gear you can buy.",
    "description": "Shows what you can sell and which mining gear you can buy.",
    "words": "Show the mining market — sellable resources + the gear shop.",
    "usage": "!market",
    "aliases": [],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "membercount",
    "area": "members",
    "feature": "utility",
    "status": "finished",
    "summary": "Shows how many people and bots are in the server.",
    "description": "Shows how many people and bots are in the server.",
    "words": "Show this server's member count — humans, bots, and total.",
    "usage": "!membercount",
    "aliases": [
      "members"
    ],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "mine",
    "area": "games",
    "feature": "mining",
    "status": "in-progress",
    "summary": "Opens the mine. Walk around and dig with buttons.",
    "description": "Opens the mine. Walk around and dig with buttons.",
    "words": "Open the grid Mine navigator — roam the world and dig.",
    "usage": "!mine",
    "aliases": [],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "mineinv",
    "area": "games",
    "feature": "mining",
    "status": "in-progress",
    "summary": "Shows everything you own, just like !inventory.",
    "description": "Shows everything you own, just like !inventory.",
    "words": "Show your unified inventory (compatibility alias for !inventory).",
    "usage": "!mineinv",
    "aliases": [
      "mineinventory"
    ],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "minemenu",
    "area": "games",
    "feature": "mining",
    "status": "in-progress",
    "summary": "Opens the mining menu.",
    "description": "Opens the mining menu.",
    "words": "Open the mining hub panel.",
    "usage": "!minemenu",
    "aliases": [],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "minestats",
    "area": "games",
    "feature": "mining",
    "status": "in-progress",
    "summary": "Shows your mining character, the same as !character.",
    "description": "Shows your mining character, the same as !character.",
    "words": "Your level, deepest place, gear and deeds (the character screen).",
    "usage": "!minestats",
    "aliases": [],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "mineworld",
    "area": "games",
    "feature": "mining",
    "status": "in-progress",
    "summary": "Shows the number that decides what this server's mine looks like. Managers can enter a new number for a new mine.",
    "description": "Shows the number that decides what this server's mine looks like. Managers can enter a new number for a new mine.",
    "words": "Show this server's mining world seed; admins reseed (!mineworld 12345).",
    "usage": "!mineworld",
    "aliases": [],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [
      "!mineworld 12345"
    ],
    "planned": []
  },
  {
    "name": "moderation",
    "area": "server",
    "feature": "moderation",
    "status": "in-progress",
    "summary": "Opens everything for moderators.",
    "description": "Opens everything for moderators.",
    "words": "Open the Moderation hub (moderator only).",
    "usage": "/moderation",
    "aliases": [],
    "permissions": "Moderators",
    "cooldown": null,
    "examples": [
      "!modmenu"
    ],
    "planned": []
  },
  {
    "name": "modlogs",
    "area": "server",
    "feature": "moderation",
    "status": "in-progress",
    "summary": "Shows the last 10 warnings, timeouts, kicks and bans of a member.",
    "description": "Shows the last 10 warnings, timeouts, kicks and bans of a member.",
    "words": "Show moderation log history for a member.",
    "usage": "!modlogs",
    "aliases": [],
    "permissions": "Moderators",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "modmenu",
    "area": "server",
    "feature": "moderation",
    "status": "in-progress",
    "summary": "Opens the moderation menu.",
    "description": "Opens the moderation menu.",
    "words": "Show the interactive moderation action panel.",
    "usage": "!modmenu",
    "aliases": [
      "moderation"
    ],
    "permissions": "Moderators",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "motivate",
    "area": "members",
    "feature": "general",
    "status": "finished",
    "summary": "Sends you some encouragement.",
    "description": "Sends you some encouragement.",
    "words": "Sends a motivational message.",
    "usage": "!motivate",
    "aliases": [],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "move",
    "area": "server",
    "feature": "channel",
    "status": "in-progress",
    "summary": "Moves a channel to another category.",
    "description": "Moves a channel to another category.",
    "words": "Move a channel to a category.",
    "usage": "!move <channel name|id> <category name|id>",
    "aliases": [],
    "permissions": "Administrators",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "myprofile",
    "area": "members",
    "feature": "utility",
    "status": "finished",
    "summary": "Opens My SuperBot: where you left off, your collections, favorites and choices.",
    "description": "Opens My SuperBot: where you left off, your collections, favorites and choices.",
    "words": "View your per-server profile card.",
    "usage": "!myprofile",
    "aliases": [],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "paragon",
    "area": "other",
    "feature": "paragon",
    "status": "finished",
    "summary": "Calculates the degree of a Bloons paragon.",
    "description": "Calculates the degree of a Bloons paragon.",
    "words": "Open the BTD6 Paragon degree calculator.",
    "usage": "!paragon",
    "aliases": [],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "pay",
    "area": "members",
    "feature": "economy",
    "status": "in-progress",
    "summary": "Sends some of your coins to another member.",
    "description": "Sends some of your coins to another member.",
    "words": "Send coins to another member.",
    "usage": "!pay @user <amount>",
    "aliases": [
      "transfer"
    ],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "permissions",
    "area": "server",
    "feature": "channel",
    "status": "in-progress",
    "summary": "Sets whether a role may write in a channel.",
    "description": "Sets whether a role may write in a channel.",
    "words": "Modify channel permissions.",
    "usage": "!permissions <name|id> <@role> <allow/deny>",
    "aliases": [],
    "permissions": "Administrators",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "pick",
    "area": "members",
    "feature": "general",
    "status": "finished",
    "summary": "Picks one of the things you name. For example: !pick pizza, soup, salad.",
    "description": "Picks one of the things you name. For example: !pick pizza, soup, salad.",
    "words": "Pick one of the things you name.",
    "usage": "!pick",
    "aliases": [
      "choose"
    ],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "ping",
    "area": "members",
    "feature": "utility",
    "status": "finished",
    "summary": "Shows how fast the bot reacts.",
    "description": "Shows how fast the bot reacts.",
    "words": "Check the bot's responsiveness — gateway + message round-trip.",
    "usage": "!ping",
    "aliases": [],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [
      "!latency"
    ],
    "planned": []
  },
  {
    "name": "pm",
    "area": "games",
    "feature": "project_moon",
    "status": "in-progress",
    "summary": "Opens the Limbus Company menu.",
    "description": "Opens the Limbus Company menu.",
    "words": "Open the Project Moon (Limbus) browse panel.",
    "usage": "!pm",
    "aliases": [
      "limbus",
      "projectmoon"
    ],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "pm damage",
    "area": "games",
    "feature": "project_moon",
    "status": "in-progress",
    "summary": "Explains a damage type: Slash, Pierce or Blunt. Without a name, you see them all.",
    "description": "Explains a damage type: Slash, Pierce or Blunt. Without a name, you see them all.",
    "words": "Look up a damage type (Slash / Pierce / Blunt) (or list them all).",
    "usage": "!pm damage",
    "aliases": [
      "damagetype"
    ],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "pm ego",
    "area": "games",
    "feature": "project_moon",
    "status": "in-progress",
    "summary": "Explains an E.G.O grade, from ZAYIN to ALEPH. Without a name, you see them all.",
    "description": "Explains an E.G.O grade, from ZAYIN to ALEPH. Without a name, you see them all.",
    "words": "Look up an E.G.O grade (ZAYIN…ALEPH) (or list them all).",
    "usage": "!pm ego",
    "aliases": [
      "grade"
    ],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "pm list",
    "area": "games",
    "feature": "project_moon",
    "status": "in-progress",
    "summary": "Shows a whole list: Sinners, Sins, damage types, E.G.O grades or status effects.",
    "description": "Shows a whole list: Sinners, Sins, damage types, E.G.O grades or status effects.",
    "words": "List a whole category (sinners / sins / damage / ego / statuses).",
    "usage": "!pm list",
    "aliases": [],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "pm lookup",
    "area": "games",
    "feature": "project_moon",
    "status": "in-progress",
    "summary": "Looks up any Limbus Company name or word.",
    "description": "Looks up any Limbus Company name or word.",
    "words": "Resolve any Limbus name/term across every category.",
    "usage": "!pm lookup",
    "aliases": [
      "search",
      "what"
    ],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "pm mechanic",
    "area": "games",
    "feature": "project_moon",
    "status": "in-progress",
    "summary": "Explains a part of combat, such as Clash, Speed or Sanity. Without a name, you see them all.",
    "description": "Explains a part of combat, such as Clash, Speed or Sanity. Without a name, you see them all.",
    "words": "Look up a combat mechanic (Clash / Speed / Sanity / …) (or list them all).",
    "usage": "!pm mechanic",
    "aliases": [
      "mechanics",
      "combat"
    ],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "pm origins",
    "area": "games",
    "feature": "project_moon",
    "status": "in-progress",
    "summary": "Shows which book each Sinner comes from.",
    "description": "Shows which book each Sinner comes from.",
    "words": "Show every Sinner ↔ the literary work it is drawn from.",
    "usage": "!pm origins",
    "aliases": [
      "origin",
      "literary"
    ],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "pm sin",
    "area": "games",
    "feature": "project_moon",
    "status": "in-progress",
    "summary": "Explains one of the 7 Sins. Without a name, you see them all.",
    "description": "Explains one of the 7 Sins. Without a name, you see them all.",
    "words": "Look up one of the 7 Sin affinities (or list them all).",
    "usage": "!pm sin",
    "aliases": [
      "sins",
      "affinity"
    ],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "pm sinner",
    "area": "games",
    "feature": "project_moon",
    "status": "in-progress",
    "summary": "Shows one of the 12 Sinners. Without a name, you see them all.",
    "description": "Shows one of the 12 Sinners. Without a name, you see them all.",
    "words": "Look up one of the 12 Sinners (or list them all).",
    "usage": "!pm sinner",
    "aliases": [
      "sinners"
    ],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "pm status",
    "area": "games",
    "feature": "project_moon",
    "status": "in-progress",
    "summary": "Explains a status effect, such as Burn, Bleed or Sinking. Without a name, you see them all.",
    "description": "Explains a status effect, such as Burn, Bleed or Sinking. Without a name, you see them all.",
    "words": "Look up a status keyword like Burn / Bleed / Sinking (or list them all).",
    "usage": "!pm status",
    "aliases": [
      "statuses",
      "keyword"
    ],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "poker",
    "area": "games",
    "feature": "casino",
    "status": "finished",
    "summary": "Opens a Texas Hold'em table in this channel, for several players.",
    "description": "Opens a Texas Hold'em table in this channel, for several players.",
    "words": "Open a multiplayer Texas Hold'em table in this channel.",
    "usage": "!poker",
    "aliases": [
      "holdem"
    ],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "poll",
    "area": "members",
    "feature": "utility",
    "status": "finished",
    "summary": "Starts a poll with 2 to 10 answers. Members vote by reacting.",
    "description": "Starts a poll with 2 to 10 answers. Members vote by reacting.",
    "words": "Create a simple reaction poll.",
    "usage": "!poll",
    "aliases": [],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "posts",
    "area": "server",
    "feature": "server_management",
    "status": "finished",
    "summary": "Plan messages that SuperBot sends at the time you choose, such as every morning.",
    "description": "Plan messages that SuperBot sends at the time you choose, such as every morning.",
    "words": "Plan messages that SuperBot sends at the time you choose.",
    "usage": "!posts",
    "aliases": [],
    "permissions": "Administrators",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "prizemenu",
    "area": "server",
    "feature": "proof_channel",
    "status": "finished",
    "summary": "Opens the menu for prize channels.",
    "description": "Opens the menu for prize channels.",
    "words": "Open the interactive prize channel management panel.",
    "usage": "!prizemenu",
    "aliases": [],
    "permissions": "Members with Manage Channels",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "prizestatus",
    "area": "server",
    "feature": "proof_channel",
    "status": "finished",
    "summary": "Shows who can see and write in #proof right now.",
    "description": "Shows who can see and write in #proof right now.",
    "words": "Show current #proof channel permissions.",
    "usage": "!prizestatus",
    "aliases": [],
    "permissions": "Members with Manage Channels",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "profile",
    "area": "members",
    "feature": "utility",
    "status": "finished",
    "summary": "Shows your member card: level, server rank and how long you are here. Add a name for someone else.",
    "description": "Shows your member card: level, server rank and how long you are here. Add a name for someone else.",
    "words": "Show your member card, or that of another member.",
    "usage": "!profile",
    "aliases": [],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "quickcraft",
    "area": "games",
    "feature": "mining",
    "status": "in-progress",
    "summary": "Makes the last gear that broke again, and puts it on.",
    "description": "Makes the last gear that broke again, and puts it on.",
    "words": "Re-craft the last gear item that broke and equip it.",
    "usage": "!quickcraft",
    "aliases": [],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "quiz",
    "area": "games",
    "feature": "quiz",
    "status": "finished",
    "summary": "Play a quiz: alone, against someone, or with everybody. For example: !quiz bloons.",
    "description": "Play a quiz: alone, against someone, or with everybody. For example: !quiz bloons.",
    "words": "Open the quiz menu, or start at once.",
    "usage": "!quiz bloons",
    "aliases": [],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "quizadmin",
    "area": "games",
    "feature": "quiz",
    "status": "finished",
    "summary": "Starts, plans or stops a quiz for everybody, and chooses which topics can be played.",
    "description": "Starts, plans or stops a quiz for everybody, and chooses which topics can be played.",
    "words": "Start, plan or stop a quiz for everybody, and choose the topics.",
    "usage": "!quizadmin",
    "aliases": [],
    "permissions": "Members with Manage Channels",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "quote",
    "area": "members",
    "feature": "general",
    "status": "finished",
    "summary": "Sends a random famous quote.",
    "description": "Sends a random famous quote.",
    "words": "",
    "usage": "!quote",
    "aliases": [],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "rank",
    "area": "members",
    "feature": "xp",
    "status": "finished",
    "summary": "Shows your place in XP and coins. Add a game or a member to see that instead.",
    "description": "Shows your place in XP and coins. Add a game or a member to see that instead.",
    "words": "Show rank in a category.",
    "usage": "!rank",
    "aliases": [],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [
      "!rank",
      "!rank xp|coins|both",
      "!rank @user",
      "!rank @user xp|coins",
      "!rank <category>"
    ],
    "planned": []
  },
  {
    "name": "reactroles",
    "area": "server",
    "feature": "role",
    "status": "in-progress",
    "summary": "Gives members a role when they react to a message with an emoji.",
    "description": "Gives members a role when they react to a message with an emoji.",
    "words": "Attach a reaction role.",
    "usage": "!reactroles <message_id> <emoji> <@role> (alone: menus)",
    "aliases": [
      "reactionroles",
      "reaktionsrollen"
    ],
    "permissions": "Members with Manage Roles",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "remind",
    "area": "members",
    "feature": "utility",
    "status": "finished",
    "summary": "Reminds you of something after the number of minutes you choose.",
    "description": "Reminds you of something after the number of minutes you choose.",
    "words": "Set a reminder.",
    "usage": "!remind <minutes> <message>",
    "aliases": [],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "removereactrole",
    "area": "server",
    "feature": "role",
    "status": "in-progress",
    "summary": "Stops giving a role for an emoji on a message.",
    "description": "Stops giving a role for an emoji on a message.",
    "words": "Remove a reaction role binding.",
    "usage": "!removereactrole <message_id> <emoji>",
    "aliases": [],
    "permissions": "Members with Manage Roles",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "rename",
    "area": "server",
    "feature": "channel",
    "status": "in-progress",
    "summary": "Gives a channel a new name.",
    "description": "Gives a channel a new name.",
    "words": "Rename a channel.",
    "usage": "!rename <old name|id> <new_name>",
    "aliases": [],
    "permissions": "Administrators",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "repair",
    "area": "games",
    "feature": "mining",
    "status": "in-progress",
    "summary": "Repairs worn gear for coins. For example: !repair pickaxe.",
    "description": "Repairs worn gear for coins. For example: !repair pickaxe.",
    "words": "Repair a worn gear item for coins (e.g. !repair pickaxe).",
    "usage": "!repair",
    "aliases": [],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [
      "!repair pickaxe"
    ],
    "planned": []
  },
  {
    "name": "reset_count",
    "area": "games",
    "feature": "counting",
    "status": "finished",
    "summary": "Starts the counting game in a channel again from the beginning.",
    "description": "Starts the counting game in a channel again from the beginning.",
    "words": "Resets the count to the starting value.",
    "usage": "!reset_count",
    "aliases": [
      "rc"
    ],
    "permissions": "Staff",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "reset_inventory",
    "area": "games",
    "feature": "mining",
    "status": "in-progress",
    "summary": "Empties a member's inventory in this server.",
    "description": "Empties a member's inventory in this server.",
    "words": "Admin-only: reset a user's inventory in THIS guild.",
    "usage": "!reset_inventory",
    "aliases": [],
    "permissions": "Staff",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "resetxp",
    "area": "members",
    "feature": "xp",
    "status": "finished",
    "summary": "Sets a member's XP back to zero. Their coins stay.",
    "description": "Sets a member's XP back to zero. Their coins stay.",
    "words": "Reset a user's XP to zero (admin only).",
    "usage": "!resetxp",
    "aliases": [],
    "permissions": "Administrators",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "rod",
    "area": "games",
    "feature": "fishing",
    "status": "in-progress",
    "summary": "Shows your fishing rod. You can buy a better one with coins.",
    "description": "Shows your fishing rod. You can buy a better one with coins.",
    "words": "View your fishing rod and upgrade it for coins.",
    "usage": "!rod",
    "aliases": [
      "rodshop",
      "buyrod"
    ],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "rodrecipes",
    "area": "games",
    "feature": "fishing",
    "status": "in-progress",
    "summary": "Shows which fish you need for each fishing rod, and how many you have.",
    "description": "Shows which fish you need for each fishing rod, and how many you have.",
    "words": "Browse every fish→rod recipe and your live progress toward each tier.",
    "usage": "!rodrecipes",
    "aliases": [
      "rodrecipe",
      "rrecipes"
    ],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "rolecreator",
    "area": "server",
    "feature": "role",
    "status": "in-progress",
    "summary": "Opens the role menu.",
    "description": "Opens the role menu.",
    "words": "Open the role hub (use !roles instead).",
    "usage": "!rolecreator",
    "aliases": [],
    "permissions": "Members with Manage Roles",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "roleinfo",
    "area": "server",
    "feature": "role",
    "status": "in-progress",
    "summary": "Shows the details of a role.",
    "description": "Shows the details of a role.",
    "words": "Show a role's details.",
    "usage": "!roleinfo <@role|name|id>",
    "aliases": [
      "ri"
    ],
    "permissions": "Administrators",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "rolemenu",
    "area": "server",
    "feature": "role",
    "status": "in-progress",
    "summary": "Makes a menu where members pick their own roles (autoroles). You see it before it is posted.",
    "description": "Makes a menu where members pick their own roles (autoroles). You see it before it is posted.",
    "words": "Build a self-assign role menu (dropdown or buttons) for members.",
    "usage": "!rolemenu",
    "aliases": [
      "selfroles"
    ],
    "permissions": "Members with Manage Roles",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "roles",
    "area": "server",
    "feature": "role",
    "status": "in-progress",
    "summary": "Opens the menu for roles.",
    "description": "Opens the menu for roles.",
    "words": "Open the role management hub.",
    "usage": "!roles",
    "aliases": [],
    "permissions": "Administrators",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "rolesettings",
    "area": "server",
    "feature": "role",
    "status": "in-progress",
    "summary": "Opens the role menu.",
    "description": "Opens the role menu.",
    "words": "Open the role management hub (alias for !roles).",
    "usage": "!rolesettings",
    "aliases": [],
    "permissions": "Administrators",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "roll",
    "area": "members",
    "feature": "general",
    "status": "finished",
    "summary": "Rolls dice. For example: !roll d20, !roll 2d6+3, !roll 10-20 or !roll d20 best.",
    "description": "Rolls dice. For example: !roll d20, !roll 2d6+3, !roll 10-20 or !roll d20 best.",
    "words": "Roll dice: d20, 2d6+3, 10-20 or d20 best.",
    "usage": "!roll",
    "aliases": [
      "dice"
    ],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "rps",
    "area": "games",
    "feature": "rps_tournament",
    "status": "in-progress",
    "summary": "Rock Paper Scissors in ten variations, from 3 to 15 choices: against the bot, a member or in a tournament.",
    "description": "Rock Paper Scissors in ten variations, from 3 to 15 choices: against the bot, a member or in a tournament.",
    "words": "The menu, or a round right away: !rps [@player] [bet] [variation].",
    "usage": "!rps",
    "aliases": [],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "rpsbot",
    "area": "games",
    "feature": "rps_tournament",
    "status": "in-progress",
    "summary": "Play a whole Rock Paper Scissors match against the bot, in any variation.",
    "description": "Play a whole Rock Paper Scissors match against the bot, in any variation.",
    "words": "Starts matches against the bot. Delegator — see _bot_matches.",
    "usage": "!rpsbot",
    "aliases": [],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "rpshelp",
    "area": "games",
    "feature": "rps_tournament",
    "status": "in-progress",
    "summary": "Explains the Rock Paper Scissors tournament.",
    "description": "Explains the Rock Paper Scissors tournament.",
    "words": "Displays help information for RPS tournament commands.",
    "usage": "!rpshelp",
    "aliases": [],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "rpsmatchup",
    "area": "games",
    "feature": "rps_tournament",
    "status": "in-progress",
    "summary": "Lets two waiting players in the tournament play against each other now.",
    "description": "Lets two waiting players in the tournament play against each other now.",
    "words": "Manually creates a match between two players who are waiting.",
    "usage": "!rpsmatchup",
    "aliases": [],
    "permissions": "Administrators",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "rpsregister",
    "area": "games",
    "feature": "rps_tournament",
    "status": "in-progress",
    "summary": "Opens the sign-up for a Rock Paper Scissors tournament. It starts by itself after ten minutes.",
    "description": "Opens the sign-up for a Rock Paper Scissors tournament. It starts by itself after ten minutes.",
    "words": "Open the sign-up.",
    "usage": "!rpsregister [@role] [entry_fee] [variation]",
    "aliases": [
      "rpsreg"
    ],
    "permissions": "Administrators",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "rpssettings",
    "area": "games",
    "feature": "rps_tournament",
    "status": "in-progress",
    "summary": "Changes the standard variation or match length for Rock Paper Scissors.",
    "description": "Changes the standard variation or match length for Rock Paper Scissors.",
    "words": "Updates bot settings.",
    "usage": "!rpssettings",
    "aliases": [],
    "permissions": "Administrators",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "rpsstart",
    "area": "games",
    "feature": "rps_tournament",
    "status": "in-progress",
    "summary": "Closes the sign-up of a Rock Paper Scissors tournament and starts it right away.",
    "description": "Closes the sign-up of a Rock Paper Scissors tournament and starts it right away.",
    "words": "Close the sign-up and start the tournament now.",
    "usage": "!rpsstart [mode] [best_of]",
    "aliases": [
      "rpsbegin"
    ],
    "permissions": "Administrators",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "sail",
    "area": "games",
    "feature": "fishing",
    "status": "in-progress",
    "summary": "Sail to deep water for rare fish that are harder to catch. Use it again to go back.",
    "description": "Sail to deep water for rare fish that are harder to catch. Use it again to go back.",
    "words": "Set sail for deepwater (or return to shore) — toggles your fishing venue.",
    "usage": "!sail",
    "aliases": [
      "setsail"
    ],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [
      "!fish"
    ],
    "planned": []
  },
  {
    "name": "security",
    "area": "server",
    "feature": "security",
    "status": "in-progress",
    "summary": "Shows how the protection against raids and new accounts is set, with a button to change it.",
    "description": "Shows how the protection against raids and new accounts is set, with a button to change it.",
    "words": "Show the current server-security policy (raid + account-age).",
    "usage": "!security",
    "aliases": [],
    "permissions": "Members with Manage Server",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "sell",
    "area": "games",
    "feature": "mining",
    "status": "in-progress",
    "summary": "Sells things you mined or fish you caught for coins. For example: !sell diamond 5.",
    "description": "Sells things you mined or fish you caught for coins. For example: !sell diamond 5.",
    "words": "Sell raw resources for coins (e.g. !sell diamond 5).",
    "usage": "!sell",
    "aliases": [],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [
      "!sell diamond 5"
    ],
    "planned": []
  },
  {
    "name": "sellall",
    "area": "games",
    "feature": "mining",
    "status": "in-progress",
    "summary": "Sells everything you mined and all your fish for coins. Your gear stays.",
    "description": "Sells everything you mined and all your fish for coins. Your gear stays.",
    "words": "Sell every raw resource in your inventory for coins.",
    "usage": "!sellall",
    "aliases": [],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "server-management",
    "area": "server",
    "feature": "server_management",
    "status": "finished",
    "summary": "Opens the menu for running the server.",
    "description": "Opens the menu for running the server.",
    "words": "Open the Server Management hub (moderation, channels, roles, cleanup, setup).",
    "usage": "/server-management",
    "aliases": [],
    "permissions": "Administrators",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "serverinfo",
    "area": "members",
    "feature": "utility",
    "status": "finished",
    "summary": "Shows information about the server, just like !info server.",
    "description": "Shows information about the server, just like !info server.",
    "words": "Alias for !info server.",
    "usage": "!serverinfo",
    "aliases": [],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "servermanagement",
    "area": "server",
    "feature": "server_management",
    "status": "finished",
    "summary": "Opens the menu for running the server.",
    "description": "Opens the menu for running the server.",
    "words": "Open the unified Server Management hub.",
    "usage": "!servermanagement",
    "aliases": [
      "servermenu",
      "guildmenu",
      "server-management"
    ],
    "permissions": "Administrators",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "serverstats",
    "area": "server",
    "feature": "admin",
    "status": "in-progress",
    "summary": "Shows how many members, channels and roles the server has.",
    "description": "Shows how many members, channels and roles the server has.",
    "words": "Display server statistics.",
    "usage": "!serverstats",
    "aliases": [],
    "permissions": "Administrators",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "set",
    "area": "server",
    "feature": "channel",
    "status": "in-progress",
    "summary": "Sets whether a role can see a channel or category.",
    "description": "Sets whether a role can see a channel or category.",
    "words": "Set access for a channel/category.",
    "usage": "!set <name|id> <@role> <True/False>",
    "aliases": [],
    "permissions": "Administrators",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "set_skip_numbers",
    "area": "games",
    "feature": "counting",
    "status": "finished",
    "summary": "Sets the step in a counting game that skips numbers. With 5 you count 5, 10, 15. The count starts again.",
    "description": "Sets the step in a counting game that skips numbers. With 5 you count 5, 10, 15. The count starts again.",
    "words": "Set the jump N for a 'skip' match (N, 2N, 3N, …).",
    "usage": "!set_skip_numbers",
    "aliases": [
      "ssn"
    ],
    "permissions": "Staff",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "setlogchannel",
    "area": "members",
    "feature": "economy",
    "status": "in-progress",
    "summary": "Picks the channel where coin changes are written down.",
    "description": "Picks the channel where coin changes are written down.",
    "words": "Set the economy log channel.",
    "usage": "!setlogchannel #channel",
    "aliases": [],
    "permissions": "Administrators",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "setrole",
    "area": "server",
    "feature": "role",
    "status": "in-progress",
    "summary": "Gives a role to members after a number of days in the server.",
    "description": "Gives a role to members after a number of days in the server.",
    "words": "Add or update a time-based role threshold.",
    "usage": "!setrole",
    "aliases": [],
    "permissions": "Administrators",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "settings",
    "area": "server",
    "feature": "settings",
    "status": "in-progress",
    "summary": "Opens all settings of the bot.",
    "description": "Opens all settings of the bot.",
    "words": "Open the Settings Manager hub (browse + edit/reset scalars).",
    "usage": "!settings",
    "aliases": [],
    "permissions": "Administrators",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "settings access",
    "area": "server",
    "feature": "settings",
    "status": "in-progress",
    "summary": "Shows who can use which part of the bot, and where. It changes nothing.",
    "description": "Shows who can use which part of the bot, and where. It changes nothing.",
    "words": "Open the read-only access-policy explorer.",
    "usage": "!settings access",
    "aliases": [],
    "permissions": "Administrators",
    "cooldown": null,
    "examples": [
      "!settings"
    ],
    "planned": []
  },
  {
    "name": "setup",
    "area": "other",
    "feature": "quick_setup",
    "status": "finished",
    "summary": "Sets the bot up in a few simple steps. Every step is saved straight away.",
    "description": "Sets the bot up in a few simple steps. Every step is saved straight away.",
    "words": "Open Essential Setup — a few simple steps, each saved instantly.",
    "usage": "!setup",
    "aliases": [
      "quicksetup",
      "essentialsetup"
    ],
    "permissions": "Administrators",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "setup-advanced",
    "area": "other",
    "feature": "setup",
    "status": "finished",
    "summary": "Opens the long setup, with every part of the bot.",
    "description": "Opens the long setup, with every part of the bot.",
    "words": "Open the advanced setup wizard (power users; /setup is the quick one).",
    "usage": "/setup-advanced",
    "aliases": [],
    "permissions": "Administrators",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "setup-delegate",
    "area": "other",
    "feature": "setup",
    "status": "finished",
    "summary": "Lets another member do the setup. Only the server owner can use this.",
    "description": "Lets another member do the setup. Only the server owner can use this.",
    "words": "Grant a member delegated setup-admin authority (owner only).",
    "usage": "/setup-delegate",
    "aliases": [],
    "permissions": "Administrators",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "setup-depth",
    "area": "other",
    "feature": "setup",
    "status": "finished",
    "summary": "Picks how long the setup is: quick, standard or everything.",
    "description": "Picks how long the setup is: quick, standard or everything.",
    "words": "Pick the wizard depth (owner/delegated admin only).",
    "usage": "/setup-depth",
    "aliases": [],
    "permissions": "Administrators",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "setup-describe",
    "area": "other",
    "feature": "setup",
    "status": "finished",
    "summary": "Pick public channels to preview before asking AI, or get local suggestions.",
    "description": "Pick public channels to preview before asking AI, or get local suggestions.",
    "words": "Review setup suggestions from channel names privately.",
    "usage": "/setup-describe",
    "aliases": [],
    "permissions": "Administrators",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "setup-hub",
    "area": "other",
    "feature": "setup",
    "status": "finished",
    "summary": "Opens the older setup menu.",
    "description": "Opens the older setup menu.",
    "words": "Open the legacy section-list hub (compat).",
    "usage": "/setup-hub",
    "aliases": [],
    "permissions": "Administrators",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "setup-reset",
    "area": "other",
    "feature": "setup",
    "status": "finished",
    "summary": "Clears the setup choices you have not applied yet.",
    "description": "Clears the setup choices you have not applied yet.",
    "words": "Clear all staged setup operations (owner/delegated admin only).",
    "usage": "/setup-reset",
    "aliases": [],
    "permissions": "Administrators",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "setup-skip",
    "area": "other",
    "feature": "setup",
    "status": "finished",
    "summary": "Skips a part of the setup.",
    "description": "Skips a part of the setup.",
    "words": "Mark a setup section as skipped (owner/delegated admin only).",
    "usage": "/setup-skip",
    "aliases": [],
    "permissions": "Administrators",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "setup-status",
    "area": "other",
    "feature": "setup",
    "status": "finished",
    "summary": "Shows how far the setup is.",
    "description": "Shows how far the setup is.",
    "words": "Quick at-a-glance setup state (read-only).",
    "usage": "/setup-status",
    "aliases": [],
    "permissions": "Administrators",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "setup-undelegate",
    "area": "other",
    "feature": "setup",
    "status": "finished",
    "summary": "Takes back someone's right to do the setup. Only the server owner can use this.",
    "description": "Takes back someone's right to do the setup. Only the server owner can use this.",
    "words": "Revoke delegated setup-admin authority (owner only).",
    "usage": "/setup-undelegate",
    "aliases": [],
    "permissions": "Administrators",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "setup-unskip",
    "area": "other",
    "feature": "setup",
    "status": "finished",
    "summary": "Brings back a part of the setup you skipped.",
    "description": "Brings back a part of the setup you skipped.",
    "words": "Remove a section from the skipped set (owner/delegated admin only).",
    "usage": "/setup-unskip",
    "aliases": [],
    "permissions": "Administrators",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "setupadvanced",
    "area": "other",
    "feature": "setup",
    "status": "finished",
    "summary": "Opens the long setup, or goes on where you stopped.",
    "description": "Opens the long setup, or goes on where you stopped.",
    "words": "Open or resume the advanced (linear) setup wizard.",
    "usage": "!setupadvanced",
    "aliases": [
      "advancedsetup"
    ],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [
      "!setup"
    ],
    "planned": []
  },
  {
    "name": "setupdescribe",
    "area": "other",
    "feature": "setup",
    "status": "finished",
    "summary": "Open /setup-describe privately. Do not post server details here.",
    "description": "Open /setup-describe privately. Do not post server details here.",
    "words": "Open the private setup suggestions command.",
    "usage": "!setupdescribe",
    "aliases": [
      "describesetup"
    ],
    "permissions": "Administrators",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "setupstatus",
    "area": "other",
    "feature": "setup",
    "status": "finished",
    "summary": "Shows how far the setup is.",
    "description": "Shows how far the setup is.",
    "words": "Quick at-a-glance setup state — prefix twin of /setup-status.",
    "usage": "!setupstatus",
    "aliases": [
      "setup-status",
      "setup_status"
    ],
    "permissions": "Administrators",
    "cooldown": null,
    "examples": [
      "!setup-status"
    ],
    "planned": []
  },
  {
    "name": "shop",
    "area": "members",
    "feature": "economy",
    "status": "in-progress",
    "summary": "Opens the shop, where you spend your coins.",
    "description": "Opens the shop, where you spend your coins.",
    "words": "Browse and buy items from the shop.",
    "usage": "!shop",
    "aliases": [],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "signup",
    "area": "members",
    "feature": "event_signup",
    "status": "finished",
    "summary": "Shows the open sign-ups, or posts a new one.",
    "description": "Shows the open sign-ups, or posts a new one.",
    "words": "Post an event sign-up, or see the open ones.",
    "usage": "!signup",
    "aliases": [],
    "permissions": "Members with Manage Channels",
    "cooldown": null,
    "examples": [
      "!signup"
    ],
    "planned": []
  },
  {
    "name": "signup bloons",
    "area": "members",
    "feature": "event_signup",
    "status": "finished",
    "summary": "Posts a sign-up for a Bloons TD 6 Social Season, with the result your team can expect.",
    "description": "Posts a sign-up for a Bloons TD 6 Social Season, with the result your team can expect.",
    "words": "Sign-up for a Bloons TD 6 Social Season, with the expected result.",
    "usage": "/signup bloons",
    "aliases": [],
    "permissions": "Members with Manage Channels",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "signup close",
    "area": "members",
    "feature": "event_signup",
    "status": "finished",
    "summary": "Closes a sign-up now.",
    "description": "Closes a sign-up now.",
    "words": "Close a sign-up now.",
    "usage": "!signup close <number>",
    "aliases": [],
    "permissions": "Members with Manage Channels",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "signup event",
    "area": "members",
    "feature": "event_signup",
    "status": "finished",
    "summary": "Posts a sign-up for any event, with your own answers.",
    "description": "Posts a sign-up for any event, with your own answers.",
    "words": "Sign-up for any event.",
    "usage": "/signup event",
    "aliases": [],
    "permissions": "Members with Manage Channels",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "signup list",
    "area": "members",
    "feature": "event_signup",
    "status": "finished",
    "summary": "Shows the open sign-ups in this server.",
    "description": "Shows the open sign-ups in this server.",
    "words": "The open sign-ups in this server.",
    "usage": "/signup list",
    "aliases": [],
    "permissions": "Members with Manage Channels",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "skill",
    "area": "games",
    "feature": "mining",
    "status": "in-progress",
    "summary": "Learns one skill. For example: !skill strong arms.",
    "description": "Learns one skill. For example: !skill strong arms.",
    "words": "Learn a skill by its name (e.g. !skill strong arms).",
    "usage": "!skill",
    "aliases": [],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [
      "!skill strong arms"
    ],
    "planned": []
  },
  {
    "name": "skills",
    "area": "games",
    "feature": "mining",
    "status": "in-progress",
    "summary": "Opens your skills. Spend points on what you want to get better at.",
    "description": "Opens your skills. Spend points on what you want to get better at.",
    "words": "Open your skill trees.",
    "usage": "!skills",
    "aliases": [],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "slowmode",
    "area": "server",
    "feature": "channel",
    "status": "in-progress",
    "summary": "Sets how long members must wait between messages in a channel.",
    "description": "Sets how long members must wait between messages in a channel.",
    "words": "Set a channel's slowmode.",
    "usage": "!slowmode <name|id> <seconds> (0 disables; max 21600 = 6h)",
    "aliases": [
      "slow"
    ],
    "permissions": "Administrators",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "speechlock",
    "area": "members",
    "feature": "uwulock",
    "status": "finished",
    "summary": "Try a funny way of talking, or see who has to talk like that now.",
    "description": "Try a funny way of talking, or see who has to talk like that now.",
    "words": "Try a speech style, or see who is locked into one: !speech.",
    "usage": "!speechlock",
    "aliases": [
      "uwulock",
      "speech",
      "speechstyles"
    ],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [
      "!speech"
    ],
    "planned": []
  },
  {
    "name": "speechlock add",
    "area": "members",
    "feature": "uwulock",
    "status": "finished",
    "summary": "Makes a member talk in a funny way for a while.",
    "description": "Makes a member talk in a funny way for a while.",
    "words": "Lock a member into a style.",
    "usage": "!speechlock add @member 10 pirate",
    "aliases": [],
    "permissions": "Members with Manage Messages",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "speechlock list",
    "area": "members",
    "feature": "uwulock",
    "status": "finished",
    "summary": "Shows who has to talk in a funny way now.",
    "description": "Shows who has to talk in a funny way now.",
    "words": "Who is speechlocked right now.",
    "usage": "/speechlock list",
    "aliases": [],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "speechlock remove",
    "area": "members",
    "feature": "uwulock",
    "status": "finished",
    "summary": "Lets a member talk normally again.",
    "description": "Lets a member talk normally again.",
    "words": "End a member's speechlock early.",
    "usage": "!speechlock remove @member",
    "aliases": [],
    "permissions": "Members with Manage Messages",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "speechlock server",
    "area": "members",
    "feature": "uwulock",
    "status": "finished",
    "summary": "Makes the whole server talk in a funny way for a while.",
    "description": "Makes the whole server talk in a funny way for a while.",
    "words": "Lock the whole server into a style.",
    "usage": "!speechlock server 10 pirate",
    "aliases": [],
    "permissions": "Members with Manage Server",
    "cooldown": null,
    "examples": [
      "!speechlock server 10 pirate"
    ],
    "planned": []
  },
  {
    "name": "speechlock server start",
    "area": "members",
    "feature": "uwulock",
    "status": "finished",
    "summary": "Makes the whole server talk in a funny way.",
    "description": "Makes the whole server talk in a funny way.",
    "words": "Make everyone talk in a style.",
    "usage": "/speechlock server start",
    "aliases": [],
    "permissions": "Members with Manage Server",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "speechlock server stop",
    "area": "members",
    "feature": "uwulock",
    "status": "finished",
    "summary": "Lets the whole server talk normally again.",
    "description": "Lets the whole server talk normally again.",
    "words": "End the whole-server lock.",
    "usage": "!speechlock server stop",
    "aliases": [],
    "permissions": "Members with Manage Server",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "spotlight",
    "area": "members",
    "feature": "community_spotlight",
    "status": "finished",
    "summary": "Shows who is active, who levelled up and who plays the most.",
    "description": "Shows who is active, who levelled up and who plays the most.",
    "words": "Show the Community Spotlight — live XP, coins, games, and level-ups.",
    "usage": "!spotlight",
    "aliases": [
      "activity"
    ],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "starboard",
    "area": "other",
    "feature": "starboard",
    "status": "finished",
    "summary": "Shows or picks the channel for the best messages, and how many stars a message needs.",
    "description": "Shows or picks the channel for the best messages, and how many stars a message needs.",
    "words": "Show or set the hall-of-fame channel + star threshold.",
    "usage": "!starboard",
    "aliases": [],
    "permissions": "Members with Manage Server",
    "cooldown": null,
    "examples": [
      "!starboard",
      "!starboard #channel [n]",
      "!starboard off"
    ],
    "planned": []
  },
  {
    "name": "starboard ignore",
    "area": "other",
    "feature": "starboard",
    "status": "finished",
    "summary": "Keeps messages from a channel off the starboard.",
    "description": "Keeps messages from a channel off the starboard.",
    "words": "Exclude a channel — its messages never enter the board.",
    "usage": "!starboard ignore",
    "aliases": [],
    "permissions": "Members with Manage Server",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "starboard off",
    "area": "other",
    "feature": "starboard",
    "status": "finished",
    "summary": "Switches the starboard off. Your settings are kept.",
    "description": "Switches the starboard off. Your settings are kept.",
    "words": "Disable the starboard (config is preserved).",
    "usage": "!starboard off",
    "aliases": [],
    "permissions": "Members with Manage Server",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "starboard panel",
    "area": "other",
    "feature": "starboard",
    "status": "finished",
    "summary": "Opens the settings for the starboard.",
    "description": "Opens the settings for the starboard.",
    "words": "Open the interactive starboard config panel.",
    "usage": "!starboard panel",
    "aliases": [],
    "permissions": "Members with Manage Server",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "starboard selfstar",
    "area": "other",
    "feature": "starboard",
    "status": "finished",
    "summary": "Sets whether a star on your own message counts. Type on or off after it.",
    "description": "Sets whether a star on your own message counts. Type on or off after it.",
    "words": "Count the author's own ⭐? !starboard selfstar on|off (default off).",
    "usage": "!starboard selfstar",
    "aliases": [],
    "permissions": "Members with Manage Server",
    "cooldown": null,
    "examples": [
      "!starboard selfstar on|off"
    ],
    "planned": []
  },
  {
    "name": "starboard unignore",
    "area": "other",
    "feature": "starboard",
    "status": "finished",
    "summary": "Lets messages from a channel onto the starboard again.",
    "description": "Lets messages from a channel onto the starboard again.",
    "words": "Stop ignoring a channel (messages there can enter the board again).",
    "usage": "!starboard unignore",
    "aliases": [],
    "permissions": "Members with Manage Server",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "start_match",
    "area": "games",
    "feature": "counting",
    "status": "finished",
    "summary": "Starts a counting game in a new channel. Pick how to count, such as normal, reverse, skip or prime.",
    "description": "Starts a counting game in a new channel. Pick how to count, such as normal, reverse, skip or prime.",
    "words": "Starts a new counting match with the specified mode.",
    "usage": "!start_match",
    "aliases": [
      "sm"
    ],
    "permissions": "Staff",
    "cooldown": null,
    "examples": [
      "!start_match skip 5"
    ],
    "planned": []
  },
  {
    "name": "startsetup",
    "area": "server",
    "feature": "welcome",
    "status": "in-progress",
    "summary": "Sets up the start for new members: a button, a character and a role that opens the server.",
    "description": "Sets up the start for new members: a button, a character and a role that opens the server.",
    "words": "Set up the start for new members: a button, a character and a role.",
    "usage": "!startsetup",
    "aliases": [],
    "permissions": "Administrators",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "stash",
    "area": "games",
    "feature": "mining",
    "status": "in-progress",
    "summary": "Puts something away in your vault. For example: !stash diamond 5.",
    "description": "Puts something away in your vault. For example: !stash diamond 5.",
    "words": "Deposit an item into your vault (e.g. !stash diamond 5).",
    "usage": "!stash",
    "aliases": [],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [
      "!stash diamond 5"
    ],
    "planned": []
  },
  {
    "name": "swearjar",
    "area": "members",
    "feature": "swearjar",
    "status": "finished",
    "summary": "Shows how often members have sworn. Add a member to see their count.",
    "description": "Shows how often members have sworn. Add a member to see their count.",
    "words": "The swear jar.",
    "usage": "!swearjar [@member]",
    "aliases": [],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [
      "!swearjar [@member]"
    ],
    "planned": []
  },
  {
    "name": "swearjar reset",
    "area": "members",
    "feature": "swearjar",
    "status": "finished",
    "summary": "Sets the swear jar back to zero, for everyone or for one member.",
    "description": "Sets the swear jar back to zero, for everyone or for one member.",
    "words": "Empty the jar or one tally.",
    "usage": "!swearjar reset [@member]",
    "aliases": [],
    "permissions": "Members with Manage Server",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "swearjar show",
    "area": "members",
    "feature": "swearjar",
    "status": "finished",
    "summary": "Shows how often members have sworn.",
    "description": "Shows how often members have sworn.",
    "words": "Show the swear jar.",
    "usage": "/swearjar show",
    "aliases": [],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "teams",
    "area": "members",
    "feature": "general",
    "status": "finished",
    "summary": "Divides names into random teams. For example: !teams 2 Ann, Bo, Cas, Dee.",
    "description": "Divides names into random teams. For example: !teams 2 Ann, Bo, Cas, Dee.",
    "words": "Divide names into random teams.",
    "usage": "!teams",
    "aliases": [],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "temprole",
    "area": "other",
    "feature": "role_grants",
    "status": "finished",
    "summary": "Gives a member a role for a limited time.",
    "description": "Gives a member a role for a limited time.",
    "words": "Give a member a role for a limited time.",
    "usage": "!temprole @member 2h @role",
    "aliases": [],
    "permissions": "Members with Manage Roles",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "temproles",
    "area": "other",
    "feature": "role_grants",
    "status": "finished",
    "summary": "Shows which temporary roles you have. Staff can look at other members too.",
    "description": "Shows which temporary roles you have. Staff can look at other members too.",
    "words": "List temporary roles.",
    "usage": "!temproles (yours) or !temproles @member (staff)",
    "aliases": [],
    "permissions": "Staff",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "thanks",
    "area": "members",
    "feature": "karma",
    "status": "in-progress",
    "summary": "Thanks a helpful member with a thank-you point.",
    "description": "Thanks a helpful member with a thank-you point.",
    "words": "Give a karma point to a helpful member.",
    "usage": "!thanks @user [reason]",
    "aliases": [
      "rep",
      "thank"
    ],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [
      "!thanks @user [reason]"
    ],
    "planned": []
  },
  {
    "name": "ticket",
    "area": "server",
    "feature": "ticket",
    "status": "finished",
    "summary": "Opens a private talk with staff, or shows your open tickets.",
    "description": "Opens a private talk with staff, or shows your open tickets.",
    "words": "Open the ticket hub — open a ticket or view your open tickets.",
    "usage": "!ticket",
    "aliases": [],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "ticket add",
    "area": "server",
    "feature": "ticket",
    "status": "finished",
    "summary": "Lets another member into this ticket.",
    "description": "Lets another member into this ticket.",
    "words": "Add a member to this ticket (staff).",
    "usage": "!ticket add",
    "aliases": [],
    "permissions": "Staff",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "ticket claim",
    "area": "server",
    "feature": "ticket",
    "status": "finished",
    "summary": "Shows that you are handling this ticket.",
    "description": "Shows that you are handling this ticket.",
    "words": "Claim the ticket in this channel (staff).",
    "usage": "!ticket claim",
    "aliases": [],
    "permissions": "Staff",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "ticket close",
    "area": "server",
    "feature": "ticket",
    "status": "finished",
    "summary": "Closes this ticket. Staff and the member who opened it can do this.",
    "description": "Closes this ticket. Staff and the member who opened it can do this.",
    "words": "Close the ticket in this channel (staff or the opener).",
    "usage": "!ticket close",
    "aliases": [],
    "permissions": "Staff",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "ticket new",
    "area": "server",
    "feature": "ticket",
    "status": "finished",
    "summary": "Opens a ticket straight away, about the subject you type.",
    "description": "Opens a ticket straight away, about the subject you type.",
    "words": "Open a ticket directly.",
    "usage": "!ticket new <subject>",
    "aliases": [
      "open",
      "create"
    ],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [
      "!ticket new <subject>"
    ],
    "planned": []
  },
  {
    "name": "ticket remove",
    "area": "server",
    "feature": "ticket",
    "status": "finished",
    "summary": "Takes a member out of this ticket.",
    "description": "Takes a member out of this ticket.",
    "words": "Remove a member from this ticket (staff).",
    "usage": "!ticket remove",
    "aliases": [],
    "permissions": "Staff",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "ticketblacklist",
    "area": "server",
    "feature": "ticket",
    "status": "finished",
    "summary": "Decides who may not open tickets.",
    "description": "Decides who may not open tickets.",
    "words": "Manage who may open tickets.",
    "usage": "!ticketblacklist add|remove @user",
    "aliases": [],
    "permissions": "Members with Manage Server",
    "cooldown": null,
    "examples": [
      "!ticketblacklist add|remove @user"
    ],
    "planned": []
  },
  {
    "name": "ticketblacklist add",
    "area": "server",
    "feature": "ticket",
    "status": "finished",
    "summary": "Stops a member from opening tickets.",
    "description": "Stops a member from opening tickets.",
    "words": "The ticketblacklist add command.",
    "usage": "!ticketblacklist add",
    "aliases": [],
    "permissions": "Members with Manage Server",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "ticketblacklist remove",
    "area": "server",
    "feature": "ticket",
    "status": "finished",
    "summary": "Lets a member open tickets again.",
    "description": "Lets a member open tickets again.",
    "words": "The ticketblacklist remove command.",
    "usage": "!ticketblacklist remove",
    "aliases": [],
    "permissions": "Members with Manage Server",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "ticketlimit",
    "area": "server",
    "feature": "ticket",
    "status": "finished",
    "summary": "Sets how many tickets a member can have open at once, from 1 to 25.",
    "description": "Sets how many tickets a member can have open at once, from 1 to 25.",
    "words": "Set the max simultaneously-open tickets per member (managers).",
    "usage": "!ticketlimit",
    "aliases": [],
    "permissions": "Members with Manage Server",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "ticketpanel",
    "area": "server",
    "feature": "ticket",
    "status": "finished",
    "summary": "Posts the message with the button that opens a ticket.",
    "description": "Posts the message with the button that opens a ticket.",
    "words": "Post the public ticket launcher panel in this channel (managers).",
    "usage": "!ticketpanel",
    "aliases": [],
    "permissions": "Members with Manage Server",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "ticketsetup",
    "area": "server",
    "feature": "ticket",
    "status": "finished",
    "summary": "Opens the settings for tickets.",
    "description": "Opens the settings for tickets.",
    "words": "Configure tickets — opens a button/dropdown panel (managers).",
    "usage": "!ticketsetup",
    "aliases": [],
    "permissions": "Members with Manage Server",
    "cooldown": null,
    "examples": [
      "!ticketsetup @StaffRole [#log-channel | none]"
    ],
    "planned": []
  },
  {
    "name": "tidepool",
    "area": "games",
    "feature": "fishing",
    "status": "in-progress",
    "summary": "Build a Tide Pool, so you catch rare fish more often. Costs coral.",
    "description": "Build a Tide Pool, so you catch rare fish more often. Costs coral.",
    "words": "Build a Tide Pool — the deepwater-coral structure that pulls rarer catches.",
    "usage": "!tidepool",
    "aliases": [
      "reef",
      "tidepools"
    ],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [
      "!sail",
      "!curios"
    ],
    "planned": []
  },
  {
    "name": "timedprize",
    "area": "server",
    "feature": "proof_channel",
    "status": "finished",
    "summary": "Lets a winner into #proof for a number of minutes. After that it closes by itself.",
    "description": "Lets a winner into #proof for a number of minutes. After that it closes by itself.",
    "words": "Grant timed access to #proof; auto-unlocks after duration minutes.",
    "usage": "!timedprize @winner <minutes>",
    "aliases": [],
    "permissions": "Members with Manage Channels",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "timeout",
    "area": "server",
    "feature": "moderation",
    "status": "in-progress",
    "summary": "Stops a member from writing or talking for a number of minutes.",
    "description": "Stops a member from writing or talking for a number of minutes.",
    "words": "Timeout a member for a given number of minutes.",
    "usage": "!timeout",
    "aliases": [],
    "permissions": "Moderators",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "titles",
    "area": "games",
    "feature": "mining",
    "status": "in-progress",
    "summary": "Shows the titles you have earned. Pick one for your character card.",
    "description": "Shows the titles you have earned. Pick one for your character card.",
    "words": "Open your titles — equip an earned title on your Character card.",
    "usage": "!titles",
    "aliases": [],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "toggle_reset_on_wrong_count",
    "area": "games",
    "feature": "counting",
    "status": "finished",
    "summary": "Switches on or off that a wrong number starts the count again.",
    "description": "Switches on or off that a wrong number starts the count again.",
    "words": "Toggles the 'reset on wrong count' feature.",
    "usage": "!toggle_reset_on_wrong_count",
    "aliases": [
      "trwc"
    ],
    "permissions": "Staff",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "toggle_turns",
    "area": "games",
    "feature": "counting",
    "status": "finished",
    "summary": "Switches on or off that members must take turns when counting.",
    "description": "Switches on or off that members must take turns when counting.",
    "words": "Toggles the 'taking turns' mode.",
    "usage": "!toggle_turns",
    "aliases": [
      "tt"
    ],
    "permissions": "Staff",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "topic",
    "area": "server",
    "feature": "channel",
    "status": "in-progress",
    "summary": "Sets the text at the top of a channel. Leave the text out to remove it.",
    "description": "Sets the text at the top of a channel. Leave the text out to remove it.",
    "words": "Set a channel's topic.",
    "usage": "!topic <name|id> <text> (omit text to clear)",
    "aliases": [
      "settopic"
    ],
    "permissions": "Administrators",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "treasury",
    "area": "members",
    "feature": "treasury",
    "status": "finished",
    "summary": "Shows how many coins the server has together. You can add some of yours.",
    "description": "Shows how many coins the server has together. You can add some of yours.",
    "words": "Open the server treasury — view the pool and contribute coins.",
    "usage": "!treasury",
    "aliases": [
      "bank",
      "pool"
    ],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "treasury contribute",
    "area": "members",
    "feature": "treasury",
    "status": "finished",
    "summary": "Gives some of your coins to the server.",
    "description": "Gives some of your coins to the server.",
    "words": "Donate *amount* of your own coins into the server treasury.",
    "usage": "!treasury contribute",
    "aliases": [
      "donate",
      "deposit"
    ],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "treasury grant",
    "area": "members",
    "feature": "treasury",
    "status": "finished",
    "summary": "Gives coins from the server's pot to a member.",
    "description": "Gives coins from the server's pot to a member.",
    "words": "Disburse *amount* from the treasury to *member* (managers only).",
    "usage": "!treasury grant",
    "aliases": [
      "disburse",
      "payout"
    ],
    "permissions": "Members with Manage Server",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "trivia",
    "area": "members",
    "feature": "general",
    "status": "finished",
    "summary": "Asks everybody here a question. The first right answer gets points. Or pick a topic: !trivia norse.",
    "description": "Asks everybody here a question. The first right answer gets points. Or pick a topic: !trivia norse.",
    "words": "Asks everybody in the channel a question.",
    "usage": "!trivia",
    "aliases": [],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "trophies",
    "area": "games",
    "feature": "fishing",
    "status": "in-progress",
    "summary": "Shows the heaviest fish caught in this server.",
    "description": "Shows the heaviest fish caught in this server.",
    "words": "Show this server's heaviest catches — the biggest-fish hall of fame.",
    "usage": "!trophies",
    "aliases": [
      "bigfish",
      "fishtrophy"
    ],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "unban",
    "area": "server",
    "feature": "moderation",
    "status": "in-progress",
    "summary": "Lets a banned person join again. You need their Discord user ID.",
    "description": "Lets a banned person join again. You need their Discord user ID.",
    "words": "Unban a user by their Discord user ID.",
    "usage": "!unban",
    "aliases": [],
    "permissions": "Moderators",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "unequip",
    "area": "games",
    "feature": "mining",
    "status": "in-progress",
    "summary": "Takes off a piece of gear.",
    "description": "Takes off a piece of gear.",
    "words": "Clear an equipment slot (tool, light, charm, or a combat piece).",
    "usage": "!unequip",
    "aliases": [],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "unlock",
    "area": "server",
    "feature": "channel",
    "status": "in-progress",
    "summary": "Opens a locked channel, so members can write again.",
    "description": "Opens a locked channel, so members can write again.",
    "words": "Unlock a channel.",
    "usage": "!unlock <name|id>",
    "aliases": [],
    "permissions": "Administrators",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "unsetrole",
    "area": "server",
    "feature": "role",
    "status": "in-progress",
    "summary": "Stops giving a role after a number of days.",
    "description": "Stops giving a role after a number of days.",
    "words": "Remove a role from time-based assignment.",
    "usage": "!unsetrole",
    "aliases": [],
    "permissions": "Administrators",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "unstash",
    "area": "games",
    "feature": "mining",
    "status": "in-progress",
    "summary": "Takes something out of your vault. For example: !unstash diamond 5.",
    "description": "Takes something out of your vault. For example: !unstash diamond 5.",
    "words": "Withdraw an item from your vault (e.g. !unstash diamond 5).",
    "usage": "!unstash",
    "aliases": [],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [
      "!unstash diamond 5"
    ],
    "planned": []
  },
  {
    "name": "use",
    "area": "games",
    "feature": "mining",
    "status": "in-progress",
    "summary": "Uses a special item, such as a torch or dynamite. For example: !use torch.",
    "description": "Uses a special item, such as a torch or dynamite. For example: !use torch.",
    "words": "Use a special item from your inventory (e.g., torch, dynamite).",
    "usage": "!use",
    "aliases": [],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "userinfo",
    "area": "members",
    "feature": "utility",
    "status": "finished",
    "summary": "Shows information about you or another member.",
    "description": "Shows information about you or another member.",
    "words": "Alias for !info user [@member].",
    "usage": "!userinfo",
    "aliases": [],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "utility",
    "area": "members",
    "feature": "utility",
    "status": "finished",
    "summary": "Opens the menu with server info, polls and reminders.",
    "description": "Opens the menu with server info, polls and reminders.",
    "words": "Open the Utility hub (server info, polls, reminders).",
    "usage": "/utility",
    "aliases": [],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "utilitymenu",
    "area": "members",
    "feature": "utility",
    "status": "finished",
    "summary": "Opens the menu with server info, polls and reminders.",
    "description": "Opens the menu with server info, polls and reminders.",
    "words": "Open the interactive utility panel.",
    "usage": "!utilitymenu",
    "aliases": [
      "utility"
    ],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "vault",
    "area": "games",
    "feature": "mining",
    "status": "in-progress",
    "summary": "Opens your vault, where you keep things apart from what you carry.",
    "description": "Opens your vault, where you keep things apart from what you carry.",
    "words": "Open your vault — a safe stash separate from your mining pack.",
    "usage": "!vault",
    "aliases": [],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "vaultupgrade",
    "area": "games",
    "feature": "mining",
    "status": "in-progress",
    "summary": "Makes your vault bigger, for coins.",
    "description": "Makes your vault bigger, for coins.",
    "words": "Buy one vault-capacity tier with coins (e.g. more room to stash).",
    "usage": "!vaultupgrade",
    "aliases": [],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "warn",
    "area": "server",
    "feature": "moderation",
    "status": "in-progress",
    "summary": "Gives a member a warning. After a number of warnings, a timeout follows by itself, or what you have set.",
    "description": "Gives a member a warning. After a number of warnings, a timeout follows by itself, or what you have set.",
    "words": "Warn a user. Escalates at the configured threshold (default: timeout).",
    "usage": "!warn",
    "aliases": [],
    "permissions": "Moderators",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "welcome",
    "area": "server",
    "feature": "welcome",
    "status": "in-progress",
    "summary": "Shows how the greetings are set.",
    "description": "Shows how the greetings are set.",
    "words": "Show the current welcome (greeting) policy for this server.",
    "usage": "!welcome",
    "aliases": [],
    "permissions": "Members with Manage Server",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "whatsnew",
    "area": "members",
    "feature": "utility",
    "status": "finished",
    "summary": "Shows what is new in SuperBot. Admins can also have it posted in a channel.",
    "description": "Shows what is new in SuperBot. Admins can also have it posted in a channel.",
    "words": "Show what is new in SuperBot.",
    "usage": "!whatsnew",
    "aliases": [
      "changelog"
    ],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "word",
    "area": "server",
    "feature": "cleanup",
    "status": "finished",
    "summary": "Shows the blocked words.",
    "description": "Shows the blocked words.",
    "words": "Manage prohibited words. Subcommands: add, remove, list.",
    "usage": "!word",
    "aliases": [],
    "permissions": "Administrators",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "word add",
    "area": "server",
    "feature": "cleanup",
    "status": "finished",
    "summary": "Blocks a word. End it with * to block longer forms too.",
    "description": "Blocks a word. End it with * to block longer forms too.",
    "words": "Adds a word to the prohibited words list (end it with * to also match longer forms: fuck* → fucking).",
    "usage": "!word add",
    "aliases": [],
    "permissions": "Administrators",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "word list",
    "area": "server",
    "feature": "cleanup",
    "status": "finished",
    "summary": "Shows all blocked words.",
    "description": "Shows all blocked words.",
    "words": "Shows all prohibited words.",
    "usage": "!word list",
    "aliases": [],
    "permissions": "Administrators",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "word remove",
    "area": "server",
    "feature": "cleanup",
    "status": "finished",
    "summary": "Allows a blocked word again.",
    "description": "Allows a blocked word again.",
    "words": "Removes a word from the prohibited words list.",
    "usage": "!word remove",
    "aliases": [],
    "permissions": "Administrators",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "wordmenu",
    "area": "server",
    "feature": "cleanup",
    "status": "finished",
    "summary": "Opens the menu for blocked words.",
    "description": "Opens the menu for blocked words.",
    "words": "Open the interactive prohibited words management panel.",
    "usage": "!wordmenu",
    "aliases": [],
    "permissions": "Administrators",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "work",
    "area": "members",
    "feature": "economy",
    "status": "in-progress",
    "summary": "Pick a job and earn coins and XP. You can work once an hour.",
    "description": "Pick a job and earn coins and XP. You can work once an hour.",
    "words": "Open the job selector and earn coins + XP (1 h cooldown).",
    "usage": "!work",
    "aliases": [],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "workshop",
    "area": "games",
    "feature": "mining",
    "status": "in-progress",
    "summary": "Opens the workshop, where you make gear, repair it, or buy and sell.",
    "description": "Opens the workshop, where you make gear, repair it, or buy and sell.",
    "words": "Open the workshop: craft, repair, forge and market.",
    "usage": "!workshop",
    "aliases": [],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "world",
    "area": "games",
    "feature": "games",
    "status": "in-progress",
    "summary": "Opens the world you can explore: mining, fishing, creatures and the farm.",
    "description": "Opens the world you can explore: mining, fishing, creatures and the farm.",
    "words": "Open the Explore world hub — the open-world town square (Mine · Fish).",
    "usage": "!world",
    "aliases": [],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [
      "!explore",
      "!world"
    ],
    "planned": []
  },
  {
    "name": "worldcard",
    "area": "games",
    "feature": "games",
    "status": "in-progress",
    "summary": "Shows your level over all games, and how you do in each one.",
    "description": "Shows your level over all games, and how you do in each one.",
    "words": "Show your cross-game world card — global level + per-game standing.",
    "usage": "!worldcard",
    "aliases": [
      "mystats"
    ],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [
      "!world"
    ],
    "planned": []
  },
  {
    "name": "xpconfig",
    "area": "members",
    "feature": "xp",
    "status": "finished",
    "summary": "Opens the settings for XP.",
    "description": "Opens the settings for XP.",
    "words": "Open the XP configuration panel (admin only).",
    "usage": "!xpconfig",
    "aliases": [],
    "permissions": "Administrators",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "xpimport",
    "area": "members",
    "feature": "xp",
    "status": "finished",
    "summary": "Copies members' levels from another bot, by reading its level-up messages. Nobody loses levels.",
    "description": "Copies members' levels from another bot, by reading its level-up messages. Nobody loses levels.",
    "words": "Import XP/levels from another bot by reading its level-up channel.",
    "usage": "!xpimport",
    "aliases": [],
    "permissions": "Administrators",
    "cooldown": null,
    "examples": [
      "!xpconfig",
      "!xpimport [source] [#channel] [limit]",
      "!xpimport help"
    ],
    "planned": []
  },
  {
    "name": "xpmenu",
    "area": "members",
    "feature": "xp",
    "status": "finished",
    "summary": "Shows your level and XP.",
    "description": "Shows your level and XP.",
    "words": "Open the XP panel showing your rank and quick admin actions.",
    "usage": "!xpmenu",
    "aliases": [],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  }
];

const GAMES = [
  {
    "id": "blackjack",
    "name": "Blackjack",
    "icon": "gamepad",
    "color": "var(--g)",
    "command": "blackjack",
    "tagline": "Beat the bot or another member to 21, for coins.",
    "description": "Beat the bot or another member to 21, for coins.",
    "howTo": [
      "Type !blackjack 50 to bet 50 coins, or !blackjack @Robin to play a member.",
      "Press Hit for a card, Stand to stop.",
      "Closest to 21 wins. Over 21 loses."
    ]
  },
  {
    "id": "fishing",
    "name": "Fishing",
    "icon": "gamepad",
    "color": "var(--sky)",
    "command": "fish",
    "tagline": "Cast a line, react when it bites, and collect every fish.",
    "description": "Cast a line, react when it bites, and collect every fish.",
    "howTo": [
      "Type !fish to cast your line.",
      "Wait. When it bites, press the button quickly.",
      "See everything you caught with !fishlog."
    ]
  },
  {
    "id": "mining",
    "name": "Mining",
    "icon": "gamepad",
    "color": "var(--g-bright)",
    "command": "mine",
    "tagline": "Walk through a mine, dig for ore and use what you find.",
    "description": "Walk through a mine, dig for ore and use what you find.",
    "howTo": [
      "Type !mine to enter the mine.",
      "Use the buttons to walk and dig.",
      "See what you found with !inventory."
    ]
  },
  {
    "id": "creature",
    "name": "Creatures",
    "icon": "gamepad",
    "color": "var(--pink)",
    "command": "catch",
    "tagline": "Go looking for creatures, catch them and fill your collection.",
    "description": "Go looking for creatures, catch them and fill your collection.",
    "howTo": [
      "Type !catch to go looking.",
      "Press the button to try to catch what you find.",
      "See your collection with !dex."
    ]
  },
  {
    "id": "casino",
    "name": "Poker",
    "icon": "gamepad",
    "color": "var(--amber)",
    "command": "poker",
    "tagline": "A Texas Hold'em table in the channel, for several players.",
    "description": "A Texas Hold'em table in the channel, for several players.",
    "howTo": [
      "Type !poker to open a table in the channel.",
      "Others press Join to take a seat.",
      "The bot deals, and everyone sees their own cards privately."
    ]
  },
  {
    "id": "deathmatch",
    "name": "Duels",
    "icon": "gamepad",
    "color": "var(--indigo)",
    "command": "dm_challenge",
    "tagline": "Challenge a member and take turns until one of you is out.",
    "description": "Challenge a member and take turns until one of you is out.",
    "howTo": [
      "Type !dm_challenge @Robin.",
      "Robin accepts with a button.",
      "Take turns until one of you is out."
    ]
  },
  {
    "id": "rps_tournament",
    "name": "Rock Paper Scissors",
    "icon": "gamepad",
    "color": "var(--g)",
    "command": "rps",
    "tagline": "Against the bot, a member, or the whole server in a tournament.",
    "description": "Against the bot, a member, or the whole server in a tournament.",
    "howTo": [
      "Type !rps to play the bot, or !rps @Robin for a member.",
      "Pick rock, paper or scissors.",
      "For a whole group, staff start a tournament with !rpsregister."
    ]
  },
  {
    "id": "farm",
    "name": "Chicken farm",
    "icon": "gamepad",
    "color": "var(--sky)",
    "command": "farm",
    "tagline": "Hens lay eggs while you are away. Sell them and buy more hens.",
    "description": "Hens lay eggs while you are away. Sell them and buy more hens.",
    "howTo": [
      "Type !farm to see your farm.",
      "Come back later: hens lay eggs while you are away.",
      "Sell the eggs and buy more hens."
    ]
  },
  {
    "id": "counting",
    "name": "Counting",
    "icon": "gamepad",
    "color": "var(--g-bright)",
    "command": "count_rules",
    "tagline": "Count up together in one channel, from simple counting to number puzzles.",
    "description": "Count up together in one channel, from simple counting to number puzzles.",
    "howTo": [
      "Staff start a match, for example !start_match normal.",
      "Members count up in that channel, one number at a time.",
      "Type !count_rules in that channel to see how it is played."
    ]
  },
  {
    "id": "adventure",
    "name": "Adventures",
    "icon": "gamepad",
    "color": "var(--pink)",
    "command": "adventure",
    "tagline": "Stories with choices, dice and fights, for one to four people.",
    "description": "Stories with choices, dice and fights, for one to four people.",
    "howTo": [
      "Type !adventure, press New adventure and post the invitation.",
      "Up to four people pick a hero. Then the host presses Begin.",
      "Choose together what happens. The dice decide whether it works."
    ]
  },
  {
    "id": "quiz",
    "name": "Quiz",
    "icon": "gamepad",
    "color": "var(--amber)",
    "command": "quiz",
    "tagline": "Trivia, mythology, Bloons and Limbus questions. Play alone, against a member, or with the…",
    "description": "Trivia, mythology, Bloons and Limbus questions. Play alone, against a member, or with the whole channel.",
    "howTo": [
      "Type !quiz and pick a topic and a mode.",
      "Tap the answer you think is right before the time is up.",
      "To challenge a member or the whole channel, use the buttons in the same menu."
    ]
  },
  {
    "id": "chain",
    "name": "Word chain",
    "icon": "gamepad",
    "color": "var(--indigo)",
    "command": "chain create",
    "tagline": "A channel where only one word is allowed. Keep the chain going.",
    "description": "A channel where only one word is allowed. Keep the chain going.",
    "howTo": [
      "An administrator starts it with a channel and a word: !chain create #hug hug.",
      "In that channel only that word is allowed.",
      "The bot removes everything else, so the chain never breaks."
    ]
  }
];

const CHANGELOG = [
  {
    "version": "2026.12.29",
    "date": "Dec 29, 2026",
    "build": "d2e2f4f15",
    "title": "Make your own quiz",
    "staff": false,
    "where": [
      "bot"
    ],
    "features": [
      "quiz"
    ],
    "points": [
      "One form holds a question, the right answer and three wrong ones. A quiz has 3 to 20 questions.",
      "Staff choose the channels and approve each quiz under /quizadmin → Community quizzes. A changed quiz goes back to them.",
      "Community quizzes give no leaderboard points or XP."
    ],
    "changes": [
      {
        "type": "added",
        "text": "Where staff turn it on, you can write a quiz of your own with Make a quiz in /quiz. Staff read it, and after their yes it can be played in that server."
      }
    ]
  },
  {
    "version": "2026.12.28",
    "date": "Dec 28, 2026",
    "build": "d2e2f4f15",
    "title": "Make role menus on the website",
    "staff": true,
    "where": [
      "website"
    ],
    "features": [
      "role"
    ],
    "points": [
      "Start from a ready-made menu, or empty. Use roles you have, or make new ones with a name and a colour.",
      "Change, copy, post again or delete the menus you have, also those made in Discord.",
      "Try it without an account in the demo server."
    ],
    "changes": [
      {
        "type": "added",
        "text": "The control panel has a page for menus where members pick their own roles. The menu stands next to your choices and changes while you type."
      }
    ]
  },
  {
    "version": "2026.12.28",
    "date": "Dec 28, 2026",
    "build": "d2e2f4f15",
    "title": "The picture filter checks forwarded pictures too",
    "staff": false,
    "where": [
      "bot"
    ],
    "features": [
      "image_moderation"
    ],
    "points": [],
    "changes": [
      {
        "type": "fixed",
        "text": "Where a server has the picture filter on, a picture in a forwarded message is now checked like one you upload. That means it is sent to OpenAI to be checked, as uploaded pictures already were. Nothing changes where the filter is off."
      }
    ]
  },
  {
    "version": "2026.12.28",
    "date": "Dec 28, 2026",
    "build": "d2e2f4f15",
    "title": "The filters read forwarded messages too",
    "staff": false,
    "where": [
      "bot"
    ],
    "features": [
      "automod",
      "cleanup"
    ],
    "points": [
      "Nothing to set up: each server's own choices count, also per channel.",
      "Staff can find old forwards with !cleanuphistory."
    ],
    "changes": [
      {
        "type": "fixed",
        "text": "Forwarding a message was a way around the filters. If a server blocks certain words, invite links or messages in capitals, a forwarded message now follows the same rules as one you type."
      }
    ]
  },
  {
    "version": "2026.12.28",
    "date": "Dec 28, 2026",
    "build": "d2e2f4f15",
    "title": "See your role menu while you make it",
    "staff": true,
    "where": [
      "bot"
    ],
    "features": [
      "role"
    ],
    "points": [
      "Everything happens in one message. No loose messages underneath.",
      "New roles are only made when you post, and the button says how many.",
      "Roles you added stay when you add more.",
      "A role with staff rights needs an extra yes.",
      "\"Autoroles\" now finds these menus too."
    ],
    "changes": [
      {
        "type": "improved",
        "text": "!rolemenu now shows the menu exactly as members will see it, in every step. Choose what it is for, such as name colours, games or notifications, and suitable roles are filled in."
      }
    ]
  },
  {
    "version": "2026.12.28",
    "date": "Dec 28, 2026",
    "build": "d2e2f4f15",
    "title": "Start with a ready-made list of blocked words",
    "staff": true,
    "where": [
      "bot",
      "website"
    ],
    "features": [
      "automod",
      "cleanup"
    ],
    "points": [],
    "changes": [
      {
        "type": "added",
        "text": "You no longer have to type every word yourself. Pick a ready-made list: swearing in English, Dutch or German, slurs, sexual words, or gift scams. You can look at all words first and change them. The list is then your own, and stays off until you switch it on. You find them on the filters page under \"Your own lists\" and in !automod under \"New word list\"."
      }
    ]
  },
  {
    "version": "2026.12.28",
    "date": "Dec 28, 2026",
    "build": "d2e2f4f15",
    "title": "Make your own lists of blocked words",
    "staff": true,
    "where": [
      "bot",
      "website"
    ],
    "features": [
      "automod",
      "cleanup"
    ],
    "points": [],
    "changes": [
      {
        "type": "added",
        "text": "Next to Blocked words you can now make lists of your own, such as \"Swearing\" or \"Spoilers\". Each list has its own channels and does its own thing: remove, remove and warn, or only tell staff. A new list is off and never warns until you say so. Put in one letter and every message with that letter goes, only in the channels you pick. You find them on the filters page and in !automod."
      }
    ]
  },
  {
    "version": "2026.12.28",
    "date": "Dec 28, 2026",
    "build": "d2e2f4f15",
    "title": "Uwulock is now called speechlock",
    "staff": false,
    "where": [
      "bot",
      "website"
    ],
    "features": [
      "uwulock"
    ],
    "points": [],
    "changes": [
      {
        "type": "improved",
        "text": "It has four ways of talking now, so the old name no longer fitted. Staff use /speechlock add or right-click someone, Apps, Speechlock. !uwulock keeps working, and settings and locks stay as they were."
      }
    ]
  },
  {
    "version": "2026.12.28",
    "date": "Dec 28, 2026",
    "build": "d2e2f4f15",
    "title": "A picture that fails says more",
    "staff": false,
    "where": [
      "bot"
    ],
    "features": [
      "ai"
    ],
    "points": [],
    "changes": [
      {
        "type": "improved",
        "text": "Sometimes the picture maker does not take a description, even a harmless one. The bot now says so and asks for other words, instead of saying that pictures are unavailable."
      }
    ]
  },
  {
    "version": "2026.12.27",
    "date": "Dec 27, 2026",
    "build": "d2e2f4f15",
    "title": "A new speaking style: Pig Latin",
    "staff": false,
    "where": [
      "bot",
      "website"
    ],
    "features": [
      "uwulock"
    ],
    "points": [
      "Links, names, numbers and words like \"not\" and \"don't\" stay as they are, so people still understand each other."
    ],
    "changes": [
      {
        "type": "added",
        "text": "Staff can now lock someone into Pig Latin: \"Hello everyone\" becomes \"Ellohay everyoneway\". Try it for yourself with the private preview in !uwulock."
      }
    ]
  },
  {
    "version": "2026.12.27",
    "date": "Dec 27, 2026",
    "build": "d2e2f4f15",
    "title": "Clearing old messages finds disguised words too",
    "staff": true,
    "where": [
      "bot"
    ],
    "features": [
      "cleanup"
    ],
    "points": [],
    "changes": [
      {
        "type": "improved",
        "text": "!cleanuphistory with your blocked words now also finds spellings like \"b4d\" or \"b a d\", when your word filter reads those too. Until now it only found the word as you typed it. Long word lists are also much faster."
      }
    ]
  },
  {
    "version": "2026.12.27",
    "date": "Dec 27, 2026",
    "build": "d2e2f4f15",
    "title": "The history page opens on every server, and Undo is more careful",
    "staff": true,
    "where": [
      "website"
    ],
    "features": [
      "settings",
      "automod",
      "ai"
    ],
    "points": [
      "If something was changed again since, the page names the person who changed that same thing.",
      "A text or list that was made empty can be put back at once, without a question about a change nobody made.",
      "An undo on the website does not switch protection off for one channel."
    ],
    "changes": [
      {
        "type": "fixed",
        "text": "The history page did not open for servers that already had older changes. Now it does, with those changes in the list."
      }
    ]
  },
  {
    "version": "2026.12.27",
    "date": "Dec 27, 2026",
    "build": "d2e2f4f15",
    "title": "History: see who changed what, and put it back",
    "staff": true,
    "where": [
      "website"
    ],
    "features": [
      "settings",
      "automod",
      "ai"
    ],
    "points": [
      "Changes made in Discord are there too.",
      "If somebody changed the same thing again since, the page says so and asks first.",
      "An undo is in the list as well, so you can undo that.",
      "Settings go back as far as the bot has them. Choices for a channel, blocked words and where the AI answers are kept from now on.",
      "Your staff log now also says when somebody changes where the AI answers."
    ],
    "changes": [
      {
        "type": "added",
        "text": "The control panel has a page with the history of your server: who changed what, when, and what it was before. Undo puts one change back."
      }
    ]
  },
  {
    "version": "2026.12.27",
    "date": "Dec 27, 2026",
    "build": "d2e2f4f15",
    "title": "Every channel its own filter rules",
    "staff": true,
    "where": [
      "bot",
      "website"
    ],
    "features": [
      "automod",
      "cleanup"
    ],
    "points": [
      "On the filters page choose a channel, and under a filter Change what happens here. In !automod choose a channel and a filter.",
      "Until you choose something, a channel stays the same as the server.",
      "Write your own line for a member whose message was removed, for each filter, or switch that line off."
    ],
    "changes": [
      {
        "type": "added",
        "text": "A filter used to do the same in the whole server. Now a channel or a category can have its own action and its own numbers: ten quick messages are fine in a chat about memes, while three are too many somewhere else."
      }
    ]
  },
  {
    "version": "2026.12.27",
    "date": "Dec 27, 2026",
    "build": "d2e2f4f15",
    "title": "A staff log you can read",
    "staff": true,
    "where": [
      "bot"
    ],
    "features": [
      "logging",
      "moderation",
      "automod"
    ],
    "points": [
      "Every kind of card has its own color: removed messages are orange, warnings and punishments red, lifted ones green, settings blue, roles and channels purple.",
      "A changed setting shows what it was and what it is now, with the same names as on the website.",
      "!automod can do more. Choose a filter to change what it does and its numbers. Leave staff alone is there too.",
      "The filter for messages in capitals is called Caps everywhere.",
      "Choices you made for a channel go away when you delete that channel."
    ],
    "changes": [
      {
        "type": "improved",
        "text": "The cards in your staff log were written for the people who build the bot. Now they say in plain words what happened, where, and who did it."
      }
    ]
  },
  {
    "version": "2026.12.27",
    "date": "Dec 27, 2026",
    "build": "d2e2f4f15",
    "title": "Help from the owner of the bot shows in your log",
    "staff": true,
    "where": [
      "bot",
      "website"
    ],
    "features": [
      "settings"
    ],
    "points": [],
    "changes": [
      {
        "type": "improved",
        "text": "The owner of SuperBot can help you set the bot up, in a server they are a member of. They could do that in Discord already; now it works on the website too. Every change they make there gets a line in your log for staff, if you have one, so you can see it and change it back."
      }
    ]
  },
  {
    "version": "2026.12.27",
    "date": "Dec 27, 2026",
    "build": "d2e2f4f15",
    "title": "Let people share the link to your own server",
    "staff": true,
    "where": [
      "bot",
      "website"
    ],
    "features": [
      "automod"
    ],
    "points": [],
    "changes": [
      {
        "type": "added",
        "text": "The invite filter removed every invite link, also one to your own server. Now you can allow those: for one channel, a category or the whole server. Links to other servers are still removed there. Look for Links to this server on the filters page, or in !automod. Nothing changes until you allow it."
      }
    ]
  },
  {
    "version": "2026.12.27",
    "date": "Dec 27, 2026",
    "build": "d2e2f4f15",
    "title": "A clearer website and control panel",
    "staff": true,
    "where": [
      "website"
    ],
    "features": [
      "settings",
      "automod",
      "ai",
      "moderation",
      "help"
    ],
    "points": [
      "Searching the control panel for \"blocked word\" now finds the filters.",
      "The setup step about your staff also lets you choose what happens after too many warnings.",
      "The AI setting says \"The bot's usual choice\" when nobody chose, and names the others in plain words.",
      "Games that are still a trial say so on the Games page too.",
      "Old addresses, such as /commands, lead to the pages of today."
    ],
    "changes": [
      {
        "type": "improved",
        "text": "A walk through the whole site as a visitor showed what was unclear, and that is fixed."
      }
    ]
  },
  {
    "version": "2026.12.27",
    "date": "Dec 27, 2026",
    "build": "d2e2f4f15",
    "title": "Filter or allow, instead of on or off",
    "staff": true,
    "where": [
      "bot",
      "website"
    ],
    "features": [
      "automod",
      "image_moderation",
      "cleanup"
    ],
    "points": [],
    "changes": [
      {
        "type": "improved",
        "text": "For one channel or category, the filter buttons now say what happens to the messages: Filter, Allow or Same as server. \"On\" was easy to read as \"links are allowed\", while it meant that the filter was on. !automod uses the same words. Only the words changed; every choice you made stays."
      }
    ]
  },
  {
    "version": "2026.12.27",
    "date": "Dec 27, 2026",
    "build": "d2e2f4f15",
    "title": "No warning for a message that is still there",
    "staff": true,
    "where": [
      "bot",
      "website"
    ],
    "features": [
      "automod",
      "image_moderation"
    ],
    "points": [],
    "changes": [
      {
        "type": "fixed",
        "text": "When the bot was not allowed to remove a message, the member still got a warning, and three warnings give a timeout. Now nobody is warned for a message that stays. The filters page is also more exact: every Discord invite link counts, also one to your own server; messages with fewer than 10 letters never count as caps; and the seconds under Spam count for two other filters too."
      }
    ]
  },
  {
    "version": "2026.12.27",
    "date": "Dec 27, 2026",
    "build": "d2e2f4f15",
    "title": "Quick messages in one channel are no longer \"spam across channels\"",
    "staff": true,
    "where": [
      "bot"
    ],
    "features": [
      "automod"
    ],
    "points": [],
    "changes": [
      {
        "type": "fixed",
        "text": "The filter for spam across channels also counted messages that were all in the same channel. So it could remove a quick chat, with the wrong reason. Now it only acts when somebody writes in two or more channels. A burst in one channel is up to the spam filter. The staff log also says in which channel a message was removed."
      }
    ]
  },
  {
    "version": "2026.12.27",
    "date": "Dec 27, 2026",
    "build": "d2e2f4f15",
    "title": "Automatic filters, with your own choice per channel",
    "staff": true,
    "where": [
      "bot",
      "website"
    ],
    "features": [
      "automod",
      "image_moderation",
      "cleanup"
    ],
    "points": [
      "Choose what each filter does: remove and warn, remove only, or only tell staff.",
      "An edited message is looked at again, so a link can not be edited in.",
      "A member sees for a few seconds why a message was removed.",
      "Staff can be left alone. That is on for servers that start using the filters now; it changed nothing for others.",
      "A thread in a channel the filters skip is skipped too."
    ],
    "changes": [
      {
        "type": "added",
        "text": "All automatic filters are on one page now: spam, invite links, repeated messages, mass pings, capitals, blocked words and pictures. Choose for the whole server, and switch one filter on or off for one channel or category. The nearest choice counts, and a thread follows its channel. In Discord, !automod shows and changes the same."
      }
    ]
  },
  {
    "version": "2026.12.27",
    "date": "Dec 27, 2026",
    "build": "d2e2f4f15",
    "title": "One switch for every feature",
    "staff": true,
    "where": [
      "website"
    ],
    "features": [
      "settings"
    ],
    "points": [],
    "changes": [
      {
        "type": "improved",
        "text": "On the control panel every feature is now in one list, with one switch and its settings underneath. Before, some had two switches that could disagree, and one of them only hid the commands. When something is on but still misses a channel, it says so and Fix it takes you there. Nothing was switched on or off by this."
      }
    ]
  },
  {
    "version": "2026.12.27",
    "date": "Dec 27, 2026",
    "build": "d2e2f4f15",
    "title": "The AI only sends you to commands you can use",
    "staff": false,
    "where": [
      "bot"
    ],
    "features": [
      "ai",
      "moderation",
      "role"
    ],
    "points": [],
    "changes": [
      {
        "type": "improved",
        "text": "Ask the AI how to do something, and for moderation, roles and fishing it now checks your own permissions and the channel first. Somebody who may ban but is not an administrator hears about the ban command. Somebody who may not hears that it is for staff."
      }
    ]
  },
  {
    "version": "2026.12.27",
    "date": "Dec 27, 2026",
    "build": "d2e2f4f15",
    "title": "A start for new members",
    "staff": true,
    "where": [
      "bot"
    ],
    "features": [
      "welcome"
    ],
    "points": [],
    "changes": [
      {
        "type": "added",
        "text": "You can welcome newcomers with one button, Begin your adventure. They choose a character, which only they can see, and get a role that opens the channels you picked. Set it up with !startsetup, or from !welcome: a preview shows every change first, and one button puts everything back. It is off until you confirm."
      }
    ]
  },
  {
    "version": "2026.12.27",
    "date": "Dec 27, 2026",
    "build": "d2e2f4f15",
    "title": "The control panel is open",
    "staff": true,
    "where": [
      "website"
    ],
    "features": [
      "settings"
    ],
    "points": [],
    "changes": [
      {
        "type": "added",
        "text": "You can now log in to the control panel with Discord and change your own server's settings on the website. It shows the servers where you are an administrator. A change on the website shows in Discord right away, and the other way round. SuperBot checks your rights itself with every change, so somebody who is no longer an administrator can't change anything."
      }
    ]
  },
  {
    "version": "2026.12.26",
    "date": "Dec 26, 2026",
    "build": "d2e2f4f15",
    "title": "News you can filter, and read in full",
    "staff": false,
    "where": [
      "bot",
      "website"
    ],
    "features": [
      "utility"
    ],
    "points": [
      "Longer news used to stop after the first paragraph, here and in /whatsnew. Now you get all of it.",
      "The page of a feature shows its latest news."
    ],
    "changes": [
      {
        "type": "improved",
        "text": "What's new is one list for the bot and the website. On the website you can choose which of the two you want to see, news for staff is marked, and every item leads to the feature it is about."
      }
    ]
  },
  {
    "version": "2026.12.26",
    "date": "Dec 26, 2026",
    "build": "d2e2f4f15",
    "title": "One name for every feature, and honest about trials",
    "staff": false,
    "where": [
      "bot",
      "website"
    ],
    "features": [
      "help",
      "settings"
    ],
    "points": [],
    "changes": [
      {
        "type": "improved",
        "text": "Every feature now has the same name in Discord, on the website and in the control panel. Karma is called Thank-you points, Deathmatch is Duels, and Automod is Automatic filters. All commands still work, and searching for the old name still finds it. A feature that works but is not proven yet says Trial, and the website tells you why. Nothing was switched on or off."
      }
    ]
  },
  {
    "version": "2026.12.26",
    "date": "Dec 26, 2026",
    "build": "d2e2f4f15",
    "title": "Setup tells you what it checked, and what the AI sees",
    "staff": true,
    "where": [
      "bot"
    ],
    "features": [
      "settings",
      "ai"
    ],
    "points": [],
    "changes": [
      {
        "type": "improved",
        "text": "In the advanced setup, Can this work? now checks every change you prepared: is the channel still there, may SuperBot post in it, can only staff read the log. It says what will not work and what it could not check, and only calls it fine when everything was checked. With /setup-describe you first see exactly what would go to the AI. Channels are only named when you pick them, and hidden channels never are. Suggestions by channel name now find your welcome channel, and leave out channels SuperBot can't use. When it has no suggestion it says so, and what you can do next."
      }
    ]
  },
  {
    "version": "2026.12.26",
    "date": "Dec 26, 2026",
    "build": "d2e2f4f15",
    "title": "A portrait for your card, from level 5",
    "staff": false,
    "where": [
      "bot"
    ],
    "features": [
      "utility"
    ],
    "points": [],
    "changes": [
      {
        "type": "added",
        "text": "From level 5 the AI can draw a character you made up for your SuperBot card. Press Portrait under your own /profile, describe someone, and only you see it until you use it. No real people and no characters from films or games. It is a trial, works where the server has the AI on, and server admins can switch it off."
      }
    ]
  },
  {
    "version": "2026.12.26",
    "date": "Dec 26, 2026",
    "build": "d2e2f4f15",
    "title": "My SuperBot is about you",
    "staff": false,
    "where": [
      "bot"
    ],
    "features": [
      "utility"
    ],
    "points": [],
    "changes": [
      {
        "type": "improved",
        "text": "/myprofile now opens with your level, the adventures you can continue, coins that are ready, your fish and creatures, and your favorites. Your settings are one press further, under My choices. Only you see this page, and what you hide from your menus stays away here too."
      }
    ]
  },
  {
    "version": "2026.12.26",
    "date": "Dec 26, 2026",
    "build": "d2e2f4f15",
    "title": "A guide and handy commands",
    "staff": false,
    "where": [
      "bot"
    ],
    "features": [
      "help"
    ],
    "points": [],
    "changes": [
      {
        "type": "added",
        "text": "Type /guide to read how the bot works, one page at a time: levels, coins, games and getting help. It also has a list of handy commands that Help does not show. Staff get a guide of their own, from the first set-up to when something does not work. Asking Help \"how does the bot work\" finds it too."
      }
    ]
  },
  {
    "version": "2026.12.26",
    "date": "Dec 26, 2026",
    "build": "d2e2f4f15",
    "title": "See what is new in SuperBot",
    "staff": false,
    "where": [
      "bot"
    ],
    "features": [
      "utility"
    ],
    "points": [],
    "changes": [
      {
        "type": "added",
        "text": "Type /whatsnew to read what changed. Server admins can also have it posted in a channel, for everyone or for staff only."
      }
    ]
  },
  {
    "version": "2026.12.26",
    "date": "Dec 26, 2026",
    "build": "d2e2f4f15",
    "title": "Check your server at a glance",
    "staff": true,
    "where": [
      "bot"
    ],
    "features": [
      "settings"
    ],
    "points": [],
    "changes": [
      {
        "type": "added",
        "text": "Check my setup is now a card: what you set up, what really works, and in which channels SuperBot can remove spam. It names the first thing to fix and has a button that takes you there."
      }
    ]
  },
  {
    "version": "2026.12.26",
    "date": "Dec 26, 2026",
    "build": "d2e2f4f15",
    "title": "See what setup will change before it does",
    "staff": true,
    "where": [
      "bot"
    ],
    "features": [
      "settings"
    ],
    "points": [],
    "changes": [
      {
        "type": "improved",
        "text": "The advanced setup now shows every change in plain words: how it is now, how it will be and why. Look at them one by one, leave some out, and only then apply."
      }
    ]
  },
  {
    "version": "2026.12.26",
    "date": "Dec 26, 2026",
    "build": "d2e2f4f15",
    "title": "Setup applies exactly what you checked",
    "staff": true,
    "where": [
      "bot"
    ],
    "features": [
      "settings"
    ],
    "points": [],
    "changes": [
      {
        "type": "fixed",
        "text": "A change someone adds while you are checking your setup is no longer lost, and trying again repeats only what failed."
      }
    ]
  },
  {
    "version": "2026.12.25",
    "date": "Dec 25, 2026",
    "build": "d2e2f4f15",
    "title": "Plan your posts with /posts",
    "staff": true,
    "where": [
      "bot"
    ],
    "features": [
      "utility"
    ],
    "points": [],
    "changes": [
      {
        "type": "added",
        "text": "Administrators can prepare messages that SuperBot sends at a time they choose: every day, on chosen days, once on a date, or every few hours. Posts do not go out yet; the page says so until this is switched on for SuperBot."
      }
    ]
  },
  {
    "version": "2026.12.25",
    "date": "Dec 25, 2026",
    "build": "d2e2f4f15",
    "title": "Setup, the AI and the control panel stop surprising you",
    "staff": true,
    "where": [
      "bot",
      "website"
    ],
    "features": [
      "settings",
      "ai",
      "xp"
    ],
    "points": [
      "A new server gets All steps as the highlighted setup button. Choosing the kind of server only fills in what you never chose: it no longer switches off a filter you had on.",
      "In Command access, Selected channels needs a channel first, and the menu shows the channels you already chose.",
      "XP and time rewards only offer roles the bot can give.",
      "When the AI can't answer, you see a sign under your message: ⚠️ no answer, 🔒 your level is too low, ⏳ too soon. It also says when it can't open a video or file.",
      "!ai forget really forgets, also when the AI may read older messages. The Behavior page has its menu again.",
      "On the website you can put changes to the Help menu back, every field says what it takes, and a channel the bot can't write in is listed under \"Needs your attention\"."
    ],
    "changes": [
      {
        "type": "fixed",
        "text": "Pressing a setup button twice no longer makes channels or roles twice, and a setup with every question answered now counts as finished."
      }
    ]
  },
  {
    "version": "2026.12.25",
    "date": "Dec 25, 2026",
    "build": "d2e2f4f15",
    "title": "Bloons: clearer answers, readable leaderboards",
    "staff": false,
    "where": [
      "bot"
    ],
    "features": [
      "btd6"
    ],
    "points": [],
    "changes": [
      {
        "type": "fixed",
        "text": "Bloons answers no longer end in a block of code-like text, race leaderboards show times and boss leaderboards show tier, cash and time. You can send in and read strategies from the !btd6 menu, rejected strategies are gone from the lists, and every command named on a Bloons screen now works."
      }
    ]
  },
  {
    "version": "2026.12.25",
    "date": "Dec 25, 2026",
    "build": "d2e2f4f15",
    "title": "Moderation, tickets and logs you can trust",
    "staff": true,
    "where": [
      "bot"
    ],
    "features": [
      "moderation",
      "cleanup",
      "ticket",
      "logging"
    ],
    "points": [],
    "changes": [
      {
        "type": "fixed",
        "text": "A banned word can no longer slip through behind a ! or a command, and adding * as a banned word is refused. The server owner can always moderate, also without a role. SuperBot now only says it deleted, kicked, timed out or slowed something down when that really happened. Pressing twice no longer opens two tickets, long tickets keep their end, and a ticket channel stays when its conversation could not be saved. !logging is written in plain words, has a button to turn logging on, and no longer offers logs that stay empty."
      }
    ]
  },
  {
    "version": "2026.12.25",
    "date": "Dec 25, 2026",
    "build": "d2e2f4f15",
    "title": "Safer bets and a full inventory",
    "staff": false,
    "where": [
      "bot"
    ],
    "features": [
      "blackjack",
      "rps_tournament",
      "inventory"
    ],
    "points": [],
    "changes": [
      {
        "type": "fixed",
        "text": "Two blackjack or Rock Paper Scissors bets in the same channel can no longer make coins disappear. The inventory opens again when you own every kind of item, the buttons of a finished game leave your next game alone, and the vault shows what an upgrade costs before you press."
      }
    ]
  },
  {
    "version": "2026.12.25",
    "date": "Dec 25, 2026",
    "build": "d2e2f4f15",
    "title": "Check your stats anywhere, moderate anywhere",
    "staff": false,
    "where": [
      "bot"
    ],
    "features": [
      "help"
    ],
    "points": [],
    "changes": [
      {
        "type": "improved",
        "text": "Slash commands that only you can see, such as /games, /quiz, /economy and /karma, now also work in channels where commands are off. Staff commands work in every channel."
      }
    ]
  },
  {
    "version": "2026.12.25",
    "date": "Dec 25, 2026",
    "build": "d2e2f4f15",
    "title": "Set up your server on the website",
    "staff": true,
    "where": [
      "website"
    ],
    "features": [
      "settings",
      "logging"
    ],
    "points": [],
    "changes": [
      {
        "type": "added",
        "text": "The control panel now walks you through welcome, staff, spam and a log, one step at a time. You can also choose there where the log, level-ups and prizes go."
      }
    ]
  },
  {
    "version": "2026.12.25",
    "date": "Dec 25, 2026",
    "build": "d2e2f4f15",
    "title": "Give every channel its own purpose",
    "staff": true,
    "where": [
      "website"
    ],
    "features": [
      "channel"
    ],
    "points": [],
    "changes": [
      {
        "type": "added",
        "text": "Server administrators can choose on the website what works in each channel, with ready-made types such as Mine, Arena and Chat only."
      }
    ]
  },
  {
    "version": "2026.12.25",
    "date": "Dec 25, 2026",
    "build": "d2e2f4f15",
    "title": "Giveaways with requirements and tickets",
    "staff": false,
    "where": [
      "bot"
    ],
    "features": [
      "proof_channel"
    ],
    "points": [],
    "changes": [
      {
        "type": "added",
        "text": "Staff can now choose who may enter a giveaway (roles, level, days in the server, a score such as creature battles won) and give loyal members more tickets. Start a giveaway in !giveaway shows a preview first. Members press My chances to see what they still need, how many tickets they have and why. Without changes, everybody has the same chance, as before."
      }
    ]
  },
  {
    "version": "2026.12.24",
    "date": "Dec 24, 2026",
    "build": "d2e2f4f15",
    "title": "The AI tells your adventure",
    "staff": false,
    "where": [
      "bot"
    ],
    "features": [
      "adventure",
      "ai"
    ],
    "points": [],
    "changes": [
      {
        "type": "added",
        "text": "In a server where AI is on, the AI tells every turn of !adventure in its own words. Press Say what you do to type your action, and Invent a story to have a new story written, about anything you like. The dice, the damage and the rules stay the game's own. Staff can turn it off under !settings, Adventures."
      }
    ]
  },
  {
    "version": "2026.12.24",
    "date": "Dec 24, 2026",
    "build": "d2e2f4f15",
    "title": "A new story for mixed teams",
    "staff": false,
    "where": [
      "bot"
    ],
    "features": [
      "adventure"
    ],
    "points": [],
    "changes": [
      {
        "type": "added",
        "text": "The Sleeping Mountain is a second adventure. In some scenes everybody does a different task at the same time, so a team with different heroes gets much further than four of the same. Some enemies heal or have hard scales until you find the right way to hit them. For who has learned many skills there is a new level: Legend."
      }
    ]
  },
  {
    "version": "2026.12.24",
    "date": "Dec 24, 2026",
    "build": "d2e2f4f15",
    "title": "Skill trees",
    "staff": false,
    "where": [
      "bot"
    ],
    "features": [
      "adventure",
      "deathmatch"
    ],
    "points": [],
    "changes": [
      {
        "type": "added",
        "text": "There is now a skill tree for each of your six stats, with 36 skills to learn. Every skill helps you in a small game and in fights. Learn twelve new special moves, like Drain, Poison blade and Coin toss, and take three of them into adventures and duels with your own gear. You get points by levelling up your stats and your game level. The points you spent before came back, so start with !skills."
      }
    ]
  },
  {
    "version": "2026.12.24",
    "date": "Dec 24, 2026",
    "build": "d2e2f4f15",
    "title": "Duels and adventures fight by the same rules",
    "staff": false,
    "where": [
      "bot"
    ],
    "features": [
      "deathmatch",
      "adventure"
    ],
    "points": [],
    "changes": [
      {
        "type": "added",
        "text": "In a duel you both choose a move in secret, and then you see what happens. Attack beats Trick, Trick gets past Defend, and Defend holds an Attack and hits back. Every character also has a special move. In an equal duel everybody is just as strong, and only those count for the leaderboard. You can also fight with your own gear: better gear helps, but you can now win against it. Enemies in adventures have weak spots, and show when they raise their guard."
      }
    ]
  },
  {
    "version": "2026.12.24",
    "date": "Dec 24, 2026",
    "build": "d2e2f4f15",
    "title": "Choose your character",
    "staff": false,
    "where": [
      "bot"
    ],
    "features": [
      "adventure"
    ],
    "points": [],
    "changes": [
      {
        "type": "added",
        "text": "You can now be a Warrior, Scout, Mage, Healer or Wanderer, each with its own look. Six stats grow with what you play: mining trains Strength, fishing Agility, quizzes Wits. What you trained helps you in adventures and duels. Start with !characters; the first choice is free."
      }
    ]
  },
  {
    "version": "2026.12.24",
    "date": "Dec 24, 2026",
    "build": "d2e2f4f15",
    "title": "A new card for your character and gear",
    "staff": false,
    "where": [
      "bot"
    ],
    "features": [
      "adventure"
    ],
    "points": [],
    "changes": [
      {
        "type": "improved",
        "text": "!character and !gear now show your character, stats and unspent skill points in one picture."
      }
    ]
  },
  {
    "version": "2026.12.24",
    "date": "Dec 24, 2026",
    "build": "d2e2f4f15",
    "title": "All skill points count",
    "staff": false,
    "where": [
      "bot"
    ],
    "features": [
      "mining"
    ],
    "points": [],
    "changes": [
      {
        "type": "fixed",
        "text": "Points in Mining, Fortune and Crafting now really give you more ore, rarer finds and more loot."
      }
    ]
  },
  {
    "version": "2026.12.24",
    "date": "Dec 24, 2026",
    "build": "d2e2f4f15",
    "title": "Fair dice for everything",
    "staff": false,
    "where": [
      "bot"
    ],
    "features": [
      "general"
    ],
    "points": [],
    "changes": [
      {
        "type": "added",
        "text": "You can now roll any dice with !roll d20, !roll 2d6+3 or !roll 10-20, flip a coin with !flip, choose with !pick and make random teams with !teams. Ask the AI for a roll and it uses the same dice."
      }
    ]
  },
  {
    "version": "2026.12.24",
    "date": "Dec 24, 2026",
    "build": "d2e2f4f15",
    "title": "Combat points count in duels",
    "staff": false,
    "where": [
      "bot"
    ],
    "features": [
      "deathmatch"
    ],
    "points": [],
    "changes": [
      {
        "type": "fixed",
        "text": "Skill points in Combat now really give you extra damage and health in a Deathmatch."
      }
    ]
  },
  {
    "version": "2026.12.24",
    "date": "Dec 24, 2026",
    "build": "d2e2f4f15",
    "title": "Adventures",
    "staff": false,
    "where": [
      "bot"
    ],
    "features": [
      "adventure"
    ],
    "points": [],
    "changes": [
      {
        "type": "added",
        "text": "Type !adventure or /adventure and play a story with up to four people, or alone. You pick a hero, choose together what happens, and the dice decide whether it works. What you do early changes what you can do later. In a fight, look at what the enemy is doing: attacking is not always best. Play it together in one evening, or choose Take your time and give everybody a day per turn. The first story is The Lost City of Aethermoor, with four endings."
      }
    ]
  },
  {
    "version": "2026.12.23",
    "date": "Dec 23, 2026",
    "build": "d2e2f4f15",
    "title": "Old menus stay away",
    "staff": false,
    "where": [
      "bot"
    ],
    "features": [
      "games"
    ],
    "points": [],
    "changes": [
      {
        "type": "fixed",
        "text": "When you opened a game from a menu, the greyed-out buttons of that menu could come back a few minutes later, in the middle of your game. That no longer happens, in any menu of the bot. In endless duels the big hit now comes at least every fourth turn, so Defend always matters."
      }
    ]
  },
  {
    "version": "2026.12.23",
    "date": "Dec 23, 2026",
    "build": "d2e2f4f15",
    "title": "Trivia for everybody, and endless duels",
    "staff": false,
    "where": [
      "bot"
    ],
    "features": [
      "quiz",
      "deathmatch"
    ],
    "points": [],
    "changes": [
      {
        "type": "added",
        "text": "!trivia now asks the whole channel a question with four answers. Everybody has one try, and the first right answer gets quiz points. You can pick a topic too, like !trivia norse. And in !deathmatch there is a new Endless run: beat the bot again and again until your lives are gone. Watch out when the bot winds up for a big hit, because Defend blocks it. Choose Easy, Normal or Hard; your record goes on a new leaderboard."
      }
    ]
  },
  {
    "version": "2026.12.23",
    "date": "Dec 23, 2026",
    "build": "d2e2f4f15",
    "title": "Endless runs in the quiz",
    "staff": false,
    "where": [
      "bot"
    ],
    "features": [
      "quiz"
    ],
    "points": [],
    "changes": [
      {
        "type": "added",
        "text": "How far do you get? In an Endless run you answer every question of a topic, and then go on with a random other one, until your lives are gone. Easy gives you three lives, Normal and Hard two. On Hard the next question comes after five seconds, ready or not. Finish a whole topic and you get a life and your helps back. The bot keeps your record per level, and there is a new leaderboard for it. Endless run replaces the old Survival mode."
      }
    ]
  },
  {
    "version": "2026.12.23",
    "date": "Dec 23, 2026",
    "build": "d2e2f4f15",
    "title": "Easy, Normal and Hard in the quiz",
    "staff": false,
    "where": [
      "bot"
    ],
    "features": [
      "quiz"
    ],
    "points": [],
    "changes": [
      {
        "type": "added",
        "text": "Pick your level when you start a quiz. Easy gives more time and help on every question, Normal gives three helps per quiz, and Hard is fast and has no help. Help means removing a wrong answer, or seeing the English names. A right answer is worth 1, 2 or 3 points on the leaderboard, and the bot remembers your level. Did you do well? Then you can go straight to the next level. Made mistakes? Press Practise my mistakes. There are 25 new easy questions about Norse mythology too."
      }
    ]
  },
  {
    "version": "2026.12.23",
    "date": "Dec 23, 2026",
    "build": "d2e2f4f15",
    "title": "Original and English names in the Norse quiz",
    "staff": false,
    "where": [
      "bot"
    ],
    "features": [
      "quiz"
    ],
    "points": [],
    "changes": [
      {
        "type": "added",
        "text": "The Norse questions now write all names the original way, such as Óðinn and Víðarr. Do you only know the English ones? Press English names under the question. Alone, the names change on the spot; in a quiz with others you get your own private copy. After each answer you see both names."
      }
    ]
  },
  {
    "version": "2026.12.23",
    "date": "Dec 23, 2026",
    "build": "d2e2f4f15",
    "title": "Winners of the week, and /leaderboard",
    "staff": false,
    "where": [
      "bot"
    ],
    "features": [
      "leaderboard"
    ],
    "points": [],
    "changes": [
      {
        "type": "added",
        "text": "SuperBot can now post the winners of the week every Monday: who was first in messages, fishing, the quiz and all other rankings, and who did best overall. Server admins turn it on by choosing a channel with Weekly winners under a leaderboard, and can look at an example first. Leaderboards also open with /leaderboard now, where you pick the ranking and the period from a list."
      }
    ]
  },
  {
    "version": "2026.12.23",
    "date": "Dec 23, 2026",
    "build": "d2e2f4f15",
    "title": "Backgrounds for quizzes and rankings",
    "staff": false,
    "where": [
      "bot"
    ],
    "features": [
      "quiz",
      "leaderboard"
    ],
    "points": [],
    "changes": [
      {
        "type": "added",
        "text": "Every quiz topic now has its own background, such as northern lights for Norse mythology and balloons for Bloons TD 6. The picture shows how far you are and your score, and you get a result picture at the end. Leaderboards show a podium with profile pictures and your own row. Server admins can pick one look for the whole server, or turn pictures off, with the Style button under !leaderboard."
      }
    ]
  },
  {
    "version": "2026.12.23",
    "date": "Dec 23, 2026",
    "build": "d2e2f4f15",
    "title": "New leaderboards",
    "staff": false,
    "where": [
      "bot"
    ],
    "features": [
      "leaderboard"
    ],
    "points": [],
    "changes": [
      {
        "type": "added",
        "text": "!leaderboard now shows who leads this week, this month and of all time. There are new boards for messages, jobs, the quiz and creature battles, and you can pick one fish, one ore, one job or one quiz topic. You always see your own place and how far the next one is. Mining now ranks the ore you dug up, so selling no longer costs you your place. Weeks and months start counting today."
      }
    ]
  },
  {
    "version": "2026.12.23",
    "date": "Dec 23, 2026",
    "build": "d2e2f4f15",
    "title": "Hide me works",
    "staff": false,
    "where": [
      "bot"
    ],
    "features": [
      "leaderboard"
    ],
    "points": [],
    "changes": [
      {
        "type": "fixed",
        "text": "Hiding yourself from the leaderboards did nothing. Now it does, on every board and in !rank, and there is a Hide me button under the leaderboard. Your scores keep counting."
      }
    ]
  },
  {
    "version": "2026.12.23",
    "date": "Dec 23, 2026",
    "build": "d2e2f4f15",
    "title": "Plan a quiz, and knockout",
    "staff": true,
    "where": [
      "bot"
    ],
    "features": [
      "quiz"
    ],
    "points": [],
    "changes": [
      {
        "type": "added",
        "text": "Staff can plan a quiz for the whole channel in !quizadmin: it starts after the time you choose, once or again and again, for example every day. There is also a new way to play together: Knockout, where one wrong answer puts you out and the last one left wins."
      }
    ]
  },
  {
    "version": "2026.12.23",
    "date": "Dec 23, 2026",
    "build": "d2e2f4f15",
    "title": "Play a quiz",
    "staff": false,
    "where": [
      "bot"
    ],
    "features": [
      "quiz"
    ],
    "points": [],
    "changes": [
      {
        "type": "added",
        "text": "Type !quiz or /quiz and pick a topic: general knowledge, Norse mythology, Bloons TD 6 or Limbus Company. Play alone, challenge a friend, or play with the whole channel. There are six ways to play, from a quiet practice round to a race to five points, and a leaderboard. The Bloons questions come from the current game data. Staff choose the topics with !quizadmin."
      }
    ]
  },
  {
    "version": "2026.12.23",
    "date": "Dec 23, 2026",
    "build": "d2e2f4f15",
    "title": "Help in plain words",
    "staff": false,
    "where": [
      "bot",
      "website"
    ],
    "features": [
      "help"
    ],
    "points": [],
    "changes": [
      {
        "type": "improved",
        "text": "!help now says in plain words what a command does, the same as this website. !help with the name of a command also shows its options and an example where that helps. The menu you get when you type / uses the same texts, and tells what to fill in. !help ban and 47 other commands used to answer that the command does not exist; that is fixed."
      }
    ]
  },
  {
    "version": "2026.12.23",
    "date": "Dec 23, 2026",
    "build": "d2e2f4f15",
    "title": "Many more Bloons answers",
    "staff": false,
    "where": [
      "bot"
    ],
    "features": [
      "btd6"
    ],
    "points": [],
    "changes": [
      {
        "type": "added",
        "text": "Ask what a Banana Farm earns, how much money you get from one round to another, which rounds have a certain Bloon, what a paragon costs, or how many pops and how much cash a degree takes. The bot now answers these straight from the game data. It used to refuse some of them, and got a few wrong."
      }
    ]
  },
  {
    "version": "2026.12.23",
    "date": "Dec 23, 2026",
    "build": "d2e2f4f15",
    "title": "The bot knows what you reply to",
    "staff": false,
    "where": [
      "bot"
    ],
    "features": [
      "ai"
    ],
    "points": [],
    "changes": [
      {
        "type": "fixed",
        "text": "Press Reply on an answer and ask further, like \"and for the ninja?\". The bot now sees which message you mean, and remembers its own ready-made answers too."
      }
    ]
  },
  {
    "version": "2026.12.23",
    "date": "Dec 23, 2026",
    "build": "d2e2f4f15",
    "title": "More is ready from the start",
    "staff": true,
    "where": [
      "bot"
    ],
    "features": [
      "welcome",
      "proof_channel",
      "counters",
      "logging"
    ],
    "points": [],
    "changes": [
      {
        "type": "improved",
        "text": "Greetings, giveaways and member counts no longer have to be switched on first. In a server the bot joins from now on, goodbyes and logs are ready too. Nothing is posted until you have picked a channel. Spam filters and AI answers stay off until you switch them on."
      }
    ]
  },
  {
    "version": "2026.12.23",
    "date": "Dec 23, 2026",
    "build": "d2e2f4f15",
    "title": "Sign-ups for events",
    "staff": false,
    "where": [
      "bot"
    ],
    "features": [
      "event_signup"
    ],
    "points": [],
    "changes": [
      {
        "type": "added",
        "text": "Staff can now post a message with buttons to see who joins an event, with /signup or !signup. Everybody sees how many people gave each answer; only the organiser and staff see the names. For a Bloons TD 6 Social Season the answers are ready-made, and the message shows how much of the event your team can expect to finish. For any other event you write your own answers."
      }
    ]
  },
  {
    "version": "2026.12.22",
    "date": "Dec 22, 2026",
    "build": "d2e2f4f15",
    "title": "The AI remembers 10 messages",
    "staff": false,
    "where": [
      "bot"
    ],
    "features": [
      "ai"
    ],
    "points": [],
    "changes": [
      {
        "type": "fixed",
        "text": "In a longer conversation the AI could think that you had said what it had said itself. That happens less now: it keeps its own answers and yours apart, and remembers the last 10 messages of a channel instead of 3, so you can come back to something from a few questions ago. It can still mix up who said something."
      }
    ]
  },
  {
    "version": "2026.12.22",
    "date": "Dec 22, 2026",
    "build": "d2e2f4f15",
    "title": "The AI can look at pictures and GIFs",
    "staff": false,
    "where": [
      "bot"
    ],
    "features": [
      "ai"
    ],
    "points": [],
    "changes": [
      {
        "type": "added",
        "text": "!ai → Turn on or off → Pictures. When an admin turns it on, the bot can answer about a picture in your message or in the message you reply to. Of a GIF it sees a few moments; of one from Discord's GIF picker, one. Pictures are sent to the AI company the bot uses, the bot keeps no copy, and there is a daily limit per member and per server."
      }
    ]
  },
  {
    "version": "2026.12.22",
    "date": "Dec 22, 2026",
    "build": "d2e2f4f15",
    "title": "One answer when a feature is off",
    "staff": true,
    "where": [
      "bot"
    ],
    "features": [
      "settings"
    ],
    "points": [],
    "changes": [
      {
        "type": "fixed",
        "text": "Using a command whose feature is turned off in a channel gave two messages saying the same. Now there is one."
      }
    ]
  },
  {
    "version": "2026.12.22",
    "date": "Dec 22, 2026",
    "build": "d2e2f4f15",
    "title": "Readable text in every picture",
    "staff": false,
    "where": [
      "bot"
    ],
    "features": [
      "xp",
      "welcome"
    ],
    "points": [],
    "changes": [
      {
        "type": "fixed",
        "text": "The live bot had no font, so rank, welcome and other pictures had tiny text and names with accents could turn into boxes. The bot now brings its own font."
      }
    ]
  },
  {
    "version": "2026.12.22",
    "date": "Dec 22, 2026",
    "build": "d2e2f4f15",
    "title": "Turning a feature off in a channel now works",
    "staff": true,
    "where": [
      "bot"
    ],
    "features": [
      "settings"
    ],
    "points": [],
    "changes": [
      {
        "type": "fixed",
        "text": "!setupadvanced → Features per channel saved your choice, but commands kept working. Now a feature that is off somewhere says so, names the channels where it does work, and disappears from Help there. Help, Settings and automatic protection always keep working."
      }
    ]
  },
  {
    "version": "2026.12.22",
    "date": "Dec 22, 2026",
    "build": "d2e2f4f15",
    "title": "The AI everywhere, but only when mentioned",
    "staff": true,
    "where": [
      "bot"
    ],
    "features": [
      "ai"
    ],
    "points": [],
    "changes": [
      {
        "type": "added",
        "text": "!ai → Turn on or off has a new choice: the bot answers in every channel, but only when someone mentions it."
      }
    ]
  },
  {
    "version": "2026.12.22",
    "date": "Dec 22, 2026",
    "build": "d2e2f4f15",
    "title": "Old buttons tell you they expired",
    "staff": false,
    "where": [
      "bot"
    ],
    "features": [
      "help"
    ],
    "points": [],
    "changes": [
      {
        "type": "fixed",
        "text": "Private pages stop working after a few minutes but kept their buttons, and pressing one only gave \"interaction failed\". The bot now says the page has expired and removes the dead buttons. Game hubs, the starboard page and duels also answer a press sooner."
      }
    ]
  },
  {
    "version": "2026.12.22",
    "date": "Dec 22, 2026",
    "build": "d2e2f4f15",
    "title": "A rank picture you can read",
    "staff": false,
    "where": [
      "bot"
    ],
    "features": [
      "xp"
    ],
    "points": [],
    "changes": [
      {
        "type": "improved",
        "text": "!rank now shows large numbers in the picture, and no longer repeats all of them above it."
      }
    ]
  },
  {
    "version": "2026.12.22",
    "date": "Dec 22, 2026",
    "build": "d2e2f4f15",
    "title": "Light speech styles show too",
    "staff": false,
    "where": [
      "bot"
    ],
    "features": [
      "uwulock"
    ],
    "points": [],
    "changes": [
      {
        "type": "improved",
        "text": "At Light, Pirate, Gangster and UwU left most sentences as typed. They now add a fitting opening or closing line and leave your own words easy to read."
      }
    ]
  },
  {
    "version": "2026.12.22",
    "date": "Dec 22, 2026",
    "build": "d2e2f4f15",
    "title": "Setup names your new Staff role",
    "staff": false,
    "where": [
      "bot"
    ],
    "features": [
      "settings",
      "role"
    ],
    "points": [],
    "changes": [
      {
        "type": "fixed",
        "text": "The last page of /setup could say \"Give your helpers the <@&None> role\". It now shows the Staff role that was made for you."
      }
    ]
  },
  {
    "version": "2026.12.22",
    "date": "Dec 22, 2026",
    "build": "d2e2f4f15",
    "title": "A speech lock always shows",
    "staff": false,
    "where": [
      "bot"
    ],
    "features": [
      "uwulock"
    ],
    "points": [],
    "changes": [
      {
        "type": "fixed",
        "text": "Under a Pirate, Gangster or UwU lock many ordinary messages came out exactly as typed. At normal strength they now get a fitting opening or closing line when there is no word to change."
      }
    ]
  },
  {
    "version": "2026.12.22",
    "date": "Dec 22, 2026",
    "build": "d2e2f4f15",
    "title": "Back works on the self-roles page",
    "staff": false,
    "where": [
      "bot"
    ],
    "features": [
      "role"
    ],
    "points": [],
    "changes": [
      {
        "type": "fixed",
        "text": "Back on the self-roles page of the Role Hub always failed. It now returns to the Role Hub, like the other role pages. Settings also say \"AI\", \"XP\" and \"DM\" properly, and \"This feature is now on\" instead of \"Enabled is now on\"."
      }
    ]
  },
  {
    "version": "2026.12.22",
    "date": "Dec 22, 2026",
    "build": "d2e2f4f15",
    "title": "Start a giveaway from !giveaway",
    "staff": false,
    "where": [
      "bot"
    ],
    "features": [
      "proof_channel"
    ],
    "points": [],
    "changes": [
      {
        "type": "improved",
        "text": "The list of running giveaways now has a Start a giveaway button. If giveaways are still off in your server, admins can turn them on right there."
      }
    ]
  },
  {
    "version": "2026.12.22",
    "date": "Dec 22, 2026",
    "build": "d2e2f4f15",
    "title": "One switch for the AI, and an answer for the owner",
    "staff": false,
    "where": [
      "bot"
    ],
    "features": [
      "ai"
    ],
    "points": [],
    "changes": [
      {
        "type": "fixed",
        "text": "!ai now has Turn on or off: off, only in channels you choose, or everywhere. Server admins get an answer right away, without reaching a level first."
      }
    ]
  },
  {
    "version": "2026.12.22",
    "date": "Dec 22, 2026",
    "build": "d2e2f4f15",
    "title": "Speech styles that sound like someone",
    "staff": false,
    "where": [
      "bot"
    ],
    "features": [
      "uwulock"
    ],
    "points": [],
    "changes": [
      {
        "type": "improved",
        "text": "Pirate, Gangster and UwU now change whole phrases and keep your meaning, names and numbers. Type !speech and press Try a style to see how you would sound; only you see it."
      }
    ]
  },
  {
    "version": "2026.12.22",
    "date": "Dec 22, 2026",
    "build": "d2e2f4f15",
    "title": "Find anything in your own words",
    "staff": false,
    "where": [
      "bot"
    ],
    "features": [
      "help"
    ],
    "points": [],
    "changes": [
      {
        "type": "added",
        "text": "Type !help followed by what you want, like !help block a word, or press 🔎 in Help or Settings, and go straight to the right page."
      }
    ]
  },
  {
    "version": "2026.12.22",
    "date": "Dec 22, 2026",
    "build": "d2e2f4f15",
    "title": "See which setting counts where you are",
    "staff": false,
    "where": [
      "bot"
    ],
    "features": [
      "settings"
    ],
    "points": [],
    "changes": [
      {
        "type": "added",
        "text": "Settings that differ per channel or per person now say what applies here, why, and offer an undo."
      }
    ]
  },
  {
    "version": "2026.12.22",
    "date": "Dec 22, 2026",
    "build": "d2e2f4f15",
    "title": "Setup without dead ends",
    "staff": false,
    "where": [
      "bot"
    ],
    "features": [
      "settings"
    ],
    "points": [],
    "changes": [
      {
        "type": "fixed",
        "text": "Start Setup answers right away, asks each thing once and no longer makes a channel you did not ask for."
      }
    ]
  },
  {
    "version": "2026.06.19",
    "date": "Jun 19, 2026",
    "build": "d2e2f4f15",
    "title": "New public bot website",
    "staff": true,
    "where": [],
    "features": [],
    "points": [],
    "changes": [
      {
        "type": "improved",
        "text": "A brand-new public website for the bot is taking shape — a marketing + reference site (features, command reference, changelog, status) separate from the developer dashboard, plus a public form to send in bugs and suggestions. More to come as it rolls out."
      }
    ]
  },
  {
    "version": "2026.06.12",
    "date": "Jun 12, 2026",
    "build": "d2e2f4f15",
    "title": "Owner review inbox on the dashboard",
    "staff": true,
    "where": [],
    "features": [],
    "points": [],
    "changes": [
      {
        "type": "improved",
        "text": "The developer dashboard now surfaces an owner review inbox, so feedback and review notes have a durable home instead of getting lost in chat."
      }
    ]
  },
  {
    "version": "2026.06.08",
    "date": "Jun 08, 2026",
    "build": "d2e2f4f15",
    "title": "Command-alias suggestions",
    "staff": true,
    "where": [],
    "features": [],
    "points": [],
    "changes": [
      {
        "type": "added",
        "text": "You can now suggest a friendly alias for any command from the dashboard's Aliases page, with a live check that the alias doesn't collide with an existing command or synonym."
      }
    ]
  }
];

const STATUS = {
  "overall": "operational",
  "uptime90": "99.9%",
  "systems": [
    {
      "name": "Core gateway",
      "desc": "Command routing & Discord connection",
      "state": "operational",
      "uptime": "99.9%",
      "latency": "40ms",
      "history": [
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational"
      ]
    },
    {
      "name": "Running The Server",
      "area": "server",
      "desc": "Welcome people, stop spam, answer questions and keep a log.",
      "state": "operational",
      "uptime": "99.9%",
      "latency": "35ms",
      "history": [
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational"
      ]
    },
    {
      "name": "Members",
      "area": "members",
      "desc": "Levels, coins, thank-you points and small extras.",
      "state": "operational",
      "uptime": "99.9%",
      "latency": "42ms",
      "history": [
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational"
      ]
    },
    {
      "name": "Games",
      "area": "games",
      "desc": "Play in the chat, alone or against each other.",
      "state": "operational",
      "uptime": "99.9%",
      "latency": "49ms",
      "history": [
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational"
      ]
    },
    {
      "name": "Ai",
      "area": "ai",
      "desc": "Optional AI answers. Off until you switch them on.",
      "state": "operational",
      "uptime": "99.9%",
      "latency": "56ms",
      "history": [
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational"
      ]
    },
    {
      "name": "More",
      "area": "other",
      "desc": "Handy extras that round out the bot.",
      "state": "operational",
      "uptime": "99.9%",
      "latency": "63ms",
      "history": [
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational"
      ]
    },
    {
      "name": "Database",
      "desc": "Persistence for XP, economy, tags & settings",
      "state": "operational",
      "uptime": "99.9%",
      "latency": "12ms",
      "history": [
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational",
        "operational"
      ]
    }
  ],
  "incidents": []
};

const FEATURES = [
  {
    "key": "ai",
    "name": "AI answers",
    "emoji": "🤖",
    "area": "ai",
    "description": "Optional AI answers: choose where the bot may answer, and check that it works.",
    "tags": [
      "ai",
      "platform",
      "diagnostics",
      "providers"
    ],
    "words": "ai platform chatgpt chat bot reply artificial intelligence kunstmatige intelligentie praten antwoord",
    "stage": "",
    "why_trial": "",
    "parts": [
      "AI advice during setup"
    ],
    "is_game": false
  },
  {
    "key": "adventure",
    "name": "Adventures",
    "emoji": "🏰",
    "area": "games",
    "description": "Stories to play together: choices, dice, fights and endings.",
    "tags": [
      "games",
      "adventure",
      "rpg",
      "story",
      "dice",
      "coop",
      "dungeon"
    ],
    "words": "story rpg dungeon dice play together avontuur verhaal samen",
    "stage": "trial",
    "why_trial": "It has not been played with three or four people yet.",
    "parts": [
      "AI storyteller"
    ],
    "is_game": true
  },
  {
    "key": "blackjack",
    "name": "Blackjack",
    "emoji": "🃏",
    "area": "games",
    "description": "Beat the bot or another member to 21, for coins.",
    "tags": [
      "games",
      "blackjack",
      "cards"
    ],
    "words": "cards 21 bet kaarten inzetten eenentwintig",
    "stage": "",
    "why_trial": "",
    "parts": [],
    "is_game": true
  },
  {
    "key": "btd6",
    "name": "Bloons TD 6",
    "emoji": "🐵",
    "area": "games",
    "description": "Ask about towers, heroes, rounds, paragons and live events, or look at your own stats.",
    "tags": [
      "games",
      "btd6",
      "bloons",
      "tower defense"
    ],
    "words": "btd6 assistant bloons tower defense towers heroes rounds apen ballonnen torens",
    "stage": "",
    "why_trial": "",
    "parts": [],
    "is_game": false
  },
  {
    "key": "farm",
    "name": "Chicken farm",
    "emoji": "🐔",
    "area": "games",
    "description": "Hens lay eggs while you are away. Sell them and buy more hens.",
    "tags": [
      "farm",
      "idle",
      "chickens",
      "eggs",
      "activities"
    ],
    "words": "hens eggs coop idle kippen eieren boerderij",
    "stage": "",
    "why_trial": "",
    "parts": [],
    "is_game": true
  },
  {
    "key": "counting",
    "name": "Counting",
    "emoji": "🔢",
    "area": "games",
    "description": "Count up together in one channel, from simple counting to number puzzles.",
    "tags": [
      "games",
      "counting",
      "community"
    ],
    "words": "count numbers puzzles tellen getallen",
    "stage": "",
    "why_trial": "",
    "parts": [],
    "is_game": true
  },
  {
    "key": "creature",
    "name": "Creatures",
    "emoji": "🐾",
    "area": "games",
    "description": "Go looking for creatures, catch them and fill your collection.",
    "tags": [
      "creatures",
      "minigame",
      "activities"
    ],
    "words": "catch battle collection wezens vangen verzamelen",
    "stage": "trial",
    "why_trial": "A full battle has not been seen in a real server yet.",
    "parts": [],
    "is_game": true
  },
  {
    "key": "deathmatch",
    "name": "Duels",
    "emoji": "⚔️",
    "area": "games",
    "description": "Challenge a member and take turns until one of you is out.",
    "tags": [
      "games",
      "duel",
      "pvp",
      "deathmatch"
    ],
    "words": "deathmatch fight battle 1v1 duel vechten gevecht",
    "stage": "",
    "why_trial": "",
    "parts": [],
    "is_game": true
  },
  {
    "key": "fishing",
    "name": "Fishing",
    "emoji": "🎣",
    "area": "games",
    "description": "Cast a line, react when it bites, and collect every fish.",
    "tags": [
      "fishing",
      "minigame",
      "activities"
    ],
    "words": "cast line catch vissen hengel vangst",
    "stage": "",
    "why_trial": "",
    "parts": [],
    "is_game": true
  },
  {
    "key": "games",
    "name": "Games",
    "emoji": "🎮",
    "area": "games",
    "description": "One menu for every game in the server.",
    "tags": [
      "games",
      "hub",
      "activities"
    ],
    "words": "menu play spelletjes spelen",
    "stage": "",
    "why_trial": "",
    "parts": [],
    "is_game": false
  },
  {
    "key": "project_moon",
    "name": "Limbus Company",
    "emoji": "🌑",
    "area": "games",
    "description": "Look up Sinners, Sins, status effects, damage types and E.G.O grades.",
    "tags": [
      "games",
      "project moon",
      "limbus",
      "reference"
    ],
    "words": "project moon sinners sins ego status",
    "stage": "trial",
    "why_trial": "Hardly anybody has used it.",
    "parts": [],
    "is_game": false
  },
  {
    "key": "mining",
    "name": "Mining",
    "emoji": "⛏️",
    "area": "games",
    "description": "Walk through a mine, dig for ore and use what you find.",
    "tags": [
      "mining",
      "resources",
      "minigame"
    ],
    "words": "dig ore gear craft mijn graven erts",
    "stage": "",
    "why_trial": "",
    "parts": [],
    "is_game": true
  },
  {
    "key": "casino",
    "name": "Poker",
    "emoji": "♠️",
    "area": "games",
    "description": "A Texas Hold'em table in the channel, for several players.",
    "tags": [
      "games",
      "casino",
      "poker",
      "cards",
      "multiplayer"
    ],
    "words": "card games casino texas holdem table kaarten pokeren",
    "stage": "trial",
    "why_trial": "It was rebuilt in December and only played with two people.",
    "parts": [],
    "is_game": true
  },
  {
    "key": "quiz",
    "name": "Quiz",
    "emoji": "🧠",
    "area": "games",
    "description": "Trivia, mythology, Bloons and Limbus questions. Play alone, against a member, or with the whole channel.",
    "tags": [
      "games",
      "quiz",
      "trivia",
      "pvp",
      "bloons",
      "limbus",
      "mythology"
    ],
    "words": "trivia questions vragen kennis",
    "stage": "",
    "why_trial": "",
    "parts": [],
    "is_game": true
  },
  {
    "key": "rps_tournament",
    "name": "Rock Paper Scissors",
    "emoji": "✂️",
    "area": "games",
    "description": "Against the bot, a member, or the whole server in a tournament.",
    "tags": [
      "games",
      "rps",
      "tournament"
    ],
    "words": "tournament steen papier schaar toernooi",
    "stage": "",
    "why_trial": "",
    "parts": [
      "Tournaments of several rounds"
    ],
    "is_game": true
  },
  {
    "key": "chain",
    "name": "Word chain",
    "emoji": "🔗",
    "area": "games",
    "description": "A channel where only one word is allowed. Keep the chain going.",
    "tags": [
      "games",
      "words",
      "chain"
    ],
    "words": "one word chain woordketting woord",
    "stage": "",
    "why_trial": "",
    "parts": [],
    "is_game": true
  },
  {
    "key": "four_twenty",
    "name": "420",
    "emoji": "🍃",
    "area": "members",
    "description": "A small joke page with 420 wisdom and number facts.",
    "tags": [
      "fun",
      "easter-egg",
      "420"
    ],
    "words": "joke wisdom number facts grap",
    "stage": "",
    "why_trial": "",
    "parts": [],
    "is_game": false
  },
  {
    "key": "community",
    "name": "Community",
    "emoji": "🌱",
    "area": "members",
    "description": "One menu for levels, roles, the starboard and other member activities.",
    "tags": [
      "community",
      "hub",
      "progression"
    ],
    "words": "menu levels roles starboard gemeenschap",
    "stage": "",
    "why_trial": "",
    "parts": [],
    "is_game": false
  },
  {
    "key": "community_spotlight",
    "name": "Community Spotlight",
    "emoji": "🌟",
    "area": "members",
    "description": "Shows who is active, who levelled up and who plays the most.",
    "tags": [
      "spotlight",
      "activity",
      "leaderboard",
      "community"
    ],
    "words": "active leaders level-ups most played actief in de kijker",
    "stage": "trial",
    "why_trial": "It has hardly been used, and overlaps with Leaderboards.",
    "parts": [],
    "is_game": false
  },
  {
    "key": "economy",
    "name": "Economy",
    "emoji": "💰",
    "area": "members",
    "description": "Members earn coins every day or by working, and spend them in the shop.",
    "tags": [
      "economy",
      "currency",
      "coins",
      "progression"
    ],
    "words": "coins money work shop pay munten geld winkel",
    "stage": "",
    "why_trial": "",
    "parts": [],
    "is_game": false
  },
  {
    "key": "event_signup",
    "name": "Event sign-ups",
    "emoji": "📋",
    "area": "members",
    "description": "Ask who joins an event. Everyone sees the count for each answer.",
    "tags": [
      "event",
      "signup",
      "rsvp",
      "attendance",
      "bloons"
    ],
    "words": "attend aanmelden evenement",
    "stage": "",
    "why_trial": "",
    "parts": [],
    "is_game": false
  },
  {
    "key": "general",
    "name": "Fun",
    "emoji": "🎲",
    "area": "members",
    "description": "Small extras, such as trivia and information about the bot.",
    "tags": [
      "general",
      "info",
      "community"
    ],
    "words": "trivia jokes quotes dice facts grappen feitjes dobbelsteen",
    "stage": "",
    "why_trial": "",
    "parts": [],
    "is_game": false
  },
  {
    "key": "help",
    "name": "Help",
    "emoji": "📚",
    "area": "members",
    "description": "Finds the right command when you say what you want to do.",
    "tags": [
      "help",
      "commands",
      "discovery"
    ],
    "words": "find command search zoeken hulp",
    "stage": "",
    "why_trial": "",
    "parts": [],
    "is_game": false
  },
  {
    "key": "inventory",
    "name": "Inventory",
    "emoji": "🎒",
    "area": "members",
    "description": "Everything you own in one place. Combine items into new ones.",
    "tags": [
      "inventory",
      "items",
      "crafting"
    ],
    "words": "items bag own craft spullen tas",
    "stage": "",
    "why_trial": "",
    "parts": [],
    "is_game": false
  },
  {
    "key": "leaderboard",
    "name": "Leaderboards",
    "emoji": "🏆",
    "area": "members",
    "description": "Who is on top in XP, coins and games.",
    "tags": [
      "leaderboard",
      "rankings",
      "stats"
    ],
    "words": "ranking top scores podium ranglijst beste",
    "stage": "",
    "why_trial": "",
    "parts": [],
    "is_game": false
  },
  {
    "key": "xp",
    "name": "Levels",
    "emoji": "⭐",
    "area": "members",
    "description": "Members earn XP by taking part, and go up in level.",
    "tags": [
      "xp",
      "levels",
      "progression",
      "leaderboard"
    ],
    "words": "xp levels experience points rank ervaring niveau rang",
    "stage": "",
    "why_trial": "",
    "parts": [],
    "is_game": false
  },
  {
    "key": "counters",
    "name": "Member counts",
    "emoji": "🔢",
    "area": "members",
    "description": "Shows how many members, people and bots you have, in the channel list.",
    "tags": [
      "counters",
      "stats",
      "members",
      "community"
    ],
    "words": "server counters how many members channel list hoeveel leden aantal",
    "stage": "trial",
    "why_trial": "It has not been checked in a real server yet.",
    "parts": [],
    "is_game": false
  },
  {
    "key": "uwulock",
    "name": "Speech styles",
    "emoji": "🗣️",
    "area": "members",
    "description": "Talk like a pirate, a gangster, in uwu or in Pig Latin.",
    "tags": [
      "speechlock",
      "uwulock",
      "speech",
      "pirate",
      "gangster",
      "uwu",
      "piglatin",
      "fun",
      "lock"
    ],
    "words": "pirate gangster uwu uwulock speechlock pig latin piglatin funny talk piraat praten",
    "stage": "",
    "why_trial": "",
    "parts": [],
    "is_game": false
  },
  {
    "key": "swearjar",
    "name": "Swear jar",
    "emoji": "🫙",
    "area": "members",
    "description": "Counts how often members swear.",
    "tags": [
      "swearjar",
      "swear",
      "jar",
      "fun",
      "leaderboard"
    ],
    "words": "vloeken schelden pot",
    "stage": "",
    "why_trial": "",
    "parts": [],
    "is_game": false
  },
  {
    "key": "karma",
    "name": "Thank-you points",
    "emoji": "✨",
    "area": "members",
    "description": "Thank somebody who helped you. Everyone can see the total.",
    "tags": [
      "karma",
      "reputation",
      "thanks",
      "progression",
      "leaderboard"
    ],
    "words": "karma thanks rep reputation helpful bedankt dank reputatie",
    "stage": "trial",
    "why_trial": "Only a few people have used it.",
    "parts": [],
    "is_game": false
  },
  {
    "key": "treasury",
    "name": "Treasury",
    "emoji": "🏛️",
    "area": "members",
    "description": "A shared pot of coins for the server. Everyone gives, managers hand out.",
    "tags": [
      "treasury",
      "economy",
      "coins",
      "governance"
    ],
    "words": "shared pot coins contribute schatkist gezamenlijke pot",
    "stage": "",
    "why_trial": "",
    "parts": [],
    "is_game": false
  },
  {
    "key": "utility",
    "name": "Utility",
    "emoji": "🔧",
    "area": "members",
    "description": "Polls, reminders and information about the server.",
    "tags": [
      "utility",
      "tools",
      "general"
    ],
    "words": "polls reminders server info news portraits profile herinnering peiling nieuws portret",
    "stage": "",
    "why_trial": "",
    "parts": [
      "Portraits by AI"
    ],
    "is_game": false
  },
  {
    "key": "admin",
    "name": "Administration",
    "emoji": "⚙️",
    "area": "server",
    "description": "For the people who run the bot: its modules and how it is doing.",
    "tags": [
      "admin",
      "cogs",
      "management",
      "diagnostics"
    ],
    "words": "modules stats beheer",
    "stage": "",
    "why_trial": "",
    "parts": [],
    "is_game": false
  },
  {
    "key": "automod",
    "name": "Automatic filters",
    "emoji": "🛡️",
    "area": "server",
    "description": "Removes spam, invite links, blocked words, capitals and mass pings. You choose where.",
    "tags": [
      "automod",
      "moderation",
      "safety",
      "spam",
      "filter"
    ],
    "words": "automod spam invite links capitals mass pings blocked words filter reclame blokkeren",
    "stage": "",
    "why_trial": "",
    "parts": [],
    "is_game": false
  },
  {
    "key": "channel",
    "name": "Channels",
    "emoji": "📐",
    "area": "server",
    "description": "Make, copy, lock and delete channels and categories.",
    "tags": [
      "channels",
      "management",
      "permissions"
    ],
    "words": "kanalen kanaal",
    "stage": "",
    "why_trial": "",
    "parts": [],
    "is_game": false
  },
  {
    "key": "cleanup",
    "name": "Cleanup",
    "emoji": "🧹",
    "area": "server",
    "description": "Blocks words you choose and tidies up old commands and messages.",
    "tags": [
      "cleanup",
      "words",
      "moderation",
      "hygiene"
    ],
    "words": "blocked words delete old commands purge opruimen woorden verbieden",
    "stage": "",
    "why_trial": "",
    "parts": [],
    "is_game": false
  },
  {
    "key": "diagnostic",
    "name": "Diagnostics",
    "emoji": "🩺",
    "area": "server",
    "description": "For the people who run the bot: health, speed and errors.",
    "tags": [
      "diagnostics",
      "health",
      "latency",
      "debug"
    ],
    "words": "health latency errors",
    "stage": "",
    "why_trial": "",
    "parts": [],
    "is_game": false
  },
  {
    "key": "proof_channel",
    "name": "Giveaways",
    "emoji": "🎉",
    "area": "server",
    "description": "Run giveaways, collect proof and give winners a private channel.",
    "tags": [
      "proof",
      "events",
      "access",
      "giveaway"
    ],
    "words": "giveaways and prizes raffle win winner proof weggeven prijs winnaar",
    "stage": "",
    "why_trial": "",
    "parts": [],
    "is_game": false
  },
  {
    "key": "moderation",
    "name": "Moderation",
    "emoji": "🔨",
    "area": "server",
    "description": "Warnings, timeouts, kicks and bans, with a record for every member.",
    "tags": [
      "moderation",
      "safety",
      "logs",
      "warn",
      "ban"
    ],
    "words": "warn timeout kick ban mute rules waarschuwen verbannen straf regels",
    "stage": "",
    "why_trial": "",
    "parts": [],
    "is_game": false
  },
  {
    "key": "image_moderation",
    "name": "Picture filter",
    "emoji": "🖼️",
    "area": "server",
    "description": "Checks uploaded pictures for sexual, violent or hateful content.",
    "tags": [
      "image",
      "moderation",
      "safety",
      "nsfw",
      "filter"
    ],
    "words": "image moderation nsfw photos block plaatjes fotos blokkeren",
    "stage": "trial",
    "why_trial": "It has not been tried out in a real server yet.",
    "parts": [],
    "is_game": false
  },
  {
    "key": "security",
    "name": "Raid protection",
    "emoji": "🚨",
    "area": "server",
    "description": "Notices raids and brand-new accounts when people join.",
    "tags": [
      "security",
      "raid",
      "moderation",
      "safety"
    ],
    "words": "server security protection against raids attack new young accounts aanval beveiliging",
    "stage": "trial",
    "why_trial": "It has not been through a real raid yet.",
    "parts": [],
    "is_game": false
  },
  {
    "key": "role",
    "name": "Roles",
    "emoji": "🎭",
    "area": "server",
    "description": "Members pick their own roles, or get them by level or by time in the server.",
    "tags": [
      "roles",
      "assignment",
      "automation"
    ],
    "words": "autorole autoroles self roles automatic role menu level time reaction rollen",
    "stage": "",
    "why_trial": "",
    "parts": [],
    "is_game": false
  },
  {
    "key": "logging",
    "name": "Server log",
    "emoji": "📝",
    "area": "server",
    "description": "Writes down what happens in the server, in a channel for staff.",
    "tags": [
      "logging",
      "audit",
      "moderation",
      "cleanup"
    ],
    "words": "server logging log of what happens deleted edited history record logboek geschiedenis",
    "stage": "",
    "why_trial": "",
    "parts": [],
    "is_game": false
  },
  {
    "key": "server_management",
    "name": "Server management",
    "emoji": "🧭",
    "area": "server",
    "description": "One menu for moderation, channels, roles, cleaning up and setup.",
    "tags": [
      "admin",
      "hub",
      "navigation",
      "operations"
    ],
    "words": "menu moderation channels roles setup beheer",
    "stage": "",
    "why_trial": "",
    "parts": [],
    "is_game": false
  },
  {
    "key": "settings",
    "name": "Settings",
    "emoji": "⚙️",
    "area": "server",
    "description": "Change every setting of the bot, and see who changed what.",
    "tags": [
      "settings",
      "configuration",
      "audit",
      "platform"
    ],
    "words": "settings manager options change configure instellingen wijzigen",
    "stage": "",
    "why_trial": "",
    "parts": [],
    "is_game": false
  },
  {
    "key": "ticket",
    "name": "Tickets",
    "emoji": "🎫",
    "area": "server",
    "description": "Members open a private channel with your staff, with a button.",
    "tags": [
      "tickets",
      "support",
      "help",
      "staff"
    ],
    "words": "support tickets help desk private question hulp vraag",
    "stage": "",
    "why_trial": "",
    "parts": [],
    "is_game": false
  },
  {
    "key": "ux_lab",
    "name": "UX Lab",
    "emoji": "🧪",
    "area": "server",
    "description": "For the people who build the bot: examples of screens.",
    "tags": [
      "admin",
      "design",
      "gallery",
      "patterns"
    ],
    "words": "screen examples",
    "stage": "",
    "why_trial": "",
    "parts": [],
    "is_game": false
  },
  {
    "key": "welcome",
    "name": "Welcome",
    "emoji": "👋",
    "area": "server",
    "description": "Greets new members, says goodbye, and can give a first role.",
    "tags": [
      "welcome",
      "greeting",
      "onboarding",
      "community"
    ],
    "words": "greet hello new members goodbye first role welkom begroeten nieuwe leden",
    "stage": "",
    "why_trial": "",
    "parts": [],
    "is_game": false
  }
];

const BUILD = {
  "commit": "d2e2f4f15",
  "subject": "Merge pull request #3013 from menno420/claude/funny-carson-yz6omj",
  "committed_at": "2027-01-01T23:08:45Z"
};

const COUNTS = {
  "commands": 554,
  "features": 48,
  "games": 12
};

const ADD_URL = "https://discord.com/oauth2/authorize?client_id=1403818430758654132";

const GUIDE = {
  "goals": [
    {
      "id": "start",
      "emoji": "🚀",
      "title": "Set the bot up",
      "blurb": "The first ten minutes in a new server.",
      "commands": [
        {
          "command": "setup",
          "does": "Walks you through the useful parts one step at a time: welcome, spam filter, logs, a reward role and tickets.",
          "example": "!setup",
          "see": "A few short steps with buttons. Every step is saved straight away, and you can skip any of them.",
          "words": "start begin install configure first new server wizard"
        },
        {
          "command": "settings",
          "does": "Shows every setting, grouped by feature, and lets you change it.",
          "example": "!settings",
          "see": "A menu of features. Pick one to see what it is set to now.",
          "words": "change options configure customise customize preferences switch"
        },
        {
          "command": "help",
          "does": "Finds the right command. Add what you want to do, in your own words.",
          "example": "!help block a word",
          "see": "A menu of everything the bot can do for you in this server, or the best matches for what you typed.",
          "words": "find command list what can you do menu guide",
          "scene": "help"
        }
      ]
    },
    {
      "id": "welcome",
      "emoji": "👋",
      "title": "Welcome new people",
      "blurb": "Greet people and give them their first role.",
      "commands": [
        {
          "command": "welcome",
          "does": "Shows how new members are greeted now, and what is switched off.",
          "example": "!welcome",
          "see": "The welcome channel, the message, and whether the picture card is on.",
          "words": "greeting greet hello join joined newcomers new members message card goodbye leave farewell auto role",
          "scene": "welcome"
        },
        {
          "command": "rolemenu",
          "does": "Makes a menu where members pick their own roles.",
          "example": "!rolemenu",
          "see": "A small builder. The result is one message with buttons or a dropdown.",
          "words": "self roles pick choose colour color pronouns role buttons dropdown reaction"
        },
        {
          "command": "temprole",
          "does": "Gives someone a role for a limited time.",
          "example": "!temprole @Sam 2h @Event",
          "see": "Sam has the role for two hours, then the bot takes it back.",
          "words": "temporary role limited time expire hour hours minutes day days while"
        },
        {
          "command": "setrole",
          "does": "Gives a role to everyone who has been in the server for some days.",
          "example": "!setrole 30 Regular",
          "see": "Members get the Regular role after 30 days.",
          "words": "time role tenure days automatic veteran loyal"
        },
        {
          "command": "roles",
          "does": "Opens everything about roles in one place.",
          "example": "!roles",
          "words": "role manage create"
        }
      ]
    },
    {
      "id": "moderation",
      "emoji": "🛡️",
      "title": "Keep order",
      "blurb": "Warnings, timeouts, filters and a record of what happened.",
      "commands": [
        {
          "command": "warn",
          "does": "Warns a member. After a number of warnings you choose, the bot acts by itself.",
          "example": "!warn @Sam posting ads",
          "see": "The warning is counted: 1 of 3. At 3, Sam gets a ten-minute timeout.",
          "words": "warning punish rule rules strike mute",
          "scene": "warn"
        },
        {
          "command": "timeout",
          "does": "Stops a member from talking for a number of minutes.",
          "example": "!timeout @Sam 10",
          "see": "Sam can read along, but cannot write for ten minutes.",
          "words": "mute silence quiet shut"
        },
        {
          "command": "clear",
          "does": "Deletes the latest messages in a channel, up to 100.",
          "example": "!clear 20",
          "see": "The last 20 messages are gone.",
          "words": "purge delete messages remove clean wipe bulk"
        },
        {
          "command": "kick",
          "does": "Removes a member, who can come back with a new invite.",
          "example": "!kick @Sam spam",
          "words": "remove throw out"
        },
        {
          "command": "ban",
          "does": "Removes a member and keeps them out.",
          "example": "!ban @Sam scam links",
          "words": "block remove forever"
        },
        {
          "command": "modlogs",
          "does": "Shows what a member was warned or punished for before.",
          "example": "!modlogs @Sam",
          "words": "history record warnings past case"
        },
        {
          "command": "automod",
          "does": "Shows which filters work in each channel, and lets you change them.",
          "example": "!automod",
          "see": "Every filter, and where it works. Pick a channel and a filter to change it there.",
          "words": "spam ads advertising links invite caps shouting flood ping filter automatic stop"
        },
        {
          "command": "word add",
          "does": "Blocks a word. Messages with it are removed.",
          "example": "!word add badword",
          "words": "block ban word swear swearing profanity blacklist filter bad words slur"
        },
        {
          "command": "security",
          "does": "Shows the protection against raids and brand-new accounts.",
          "example": "!security",
          "words": "raid attack bots young accounts lockdown protection"
        },
        {
          "command": "logging",
          "does": "Chooses where the bot writes down what happens in the server.",
          "example": "!logging",
          "see": "A panel with a channel for moderation, and one for edited and deleted messages, joins and roles.",
          "words": "log deleted messages edited who audit record history joined left"
        },
        {
          "command": "lock",
          "does": "Closes a channel so members cannot write in it.",
          "example": "!lock general",
          "words": "close channel stop writing unlock"
        },
        {
          "command": "slowmode",
          "does": "Makes members wait between messages.",
          "example": "!slowmode general 10",
          "see": "Everyone waits ten seconds between messages in #general.",
          "words": "slow down calm wait seconds"
        }
      ]
    },
    {
      "id": "help-desk",
      "emoji": "🎫",
      "title": "Help your members",
      "blurb": "Private tickets for questions and reports.",
      "commands": [
        {
          "command": "ticket",
          "does": "Opens a private channel between a member and your staff.",
          "example": "!ticket",
          "see": "A new channel only you and the staff can see.",
          "words": "support help question report contact staff mods modmail private problem"
        },
        {
          "command": "ticketpanel",
          "does": "Posts a message with a button that opens a ticket.",
          "example": "!ticketpanel",
          "see": "A message in the channel. Members press the button when they need you.",
          "words": "ticket button support desk"
        },
        {
          "command": "ticketsetup",
          "does": "Chooses who answers tickets and where they are kept.",
          "example": "!ticketsetup",
          "words": "ticket configure staff role transcript"
        }
      ]
    },
    {
      "id": "levels",
      "emoji": "⭐",
      "title": "Reward activity",
      "blurb": "Levels, thanks and leaderboards.",
      "commands": [
        {
          "command": "rank",
          "does": "Shows your level, XP and place in the server.",
          "example": "!rank",
          "see": "A picture card with your level and how far the next one is.",
          "words": "xp level experience points progress card stats",
          "scene": "rank"
        },
        {
          "command": "leaderboard",
          "does": "Shows who is on top: XP, coins or games.",
          "example": "!leaderboard",
          "words": "top ranking best most active highest"
        },
        {
          "command": "thanks",
          "does": "Thanks somebody who helped you.",
          "example": "!thanks @Robin for the tip",
          "see": "Robin gets a thank-you point.",
          "words": "karma rep reputation helpful thank points"
        },
        {
          "command": "starboard",
          "does": "Collects the messages your members liked best.",
          "example": "!starboard #best-of 3",
          "see": "A message with three stars is copied to #best-of.",
          "words": "star best messages hall of fame popular favourite pin"
        },
        {
          "command": "spotlight",
          "does": "Shows who was active lately.",
          "example": "!spotlight",
          "words": "activity active members week"
        }
      ]
    },
    {
      "id": "games",
      "emoji": "🎮",
      "title": "Play something",
      "blurb": "Games in the chat, alone or against each other.",
      "commands": [
        {
          "command": "blackjack",
          "does": "Play blackjack against the bot, or challenge someone.",
          "example": "!blackjack 50",
          "see": "Your cards, with buttons to hit or stand.",
          "words": "cards casino bet gamble 21 bj",
          "scene": "blackjack"
        },
        {
          "command": "fish",
          "does": "Cast a line and reel in when it bites.",
          "example": "!fish",
          "see": "A short wait, a bite, and one button to press in time.",
          "words": "fishing catch rod sea relax",
          "scene": "fish"
        },
        {
          "command": "mine",
          "does": "Dig for ore, step by step.",
          "example": "!mine",
          "words": "mining dig cave ore pickaxe"
        },
        {
          "command": "catch",
          "does": "Find a creature and catch it for your collection.",
          "example": "!catch",
          "words": "creatures pets collect monster hunt"
        },
        {
          "command": "rps",
          "does": "Rock paper scissors, against the bot or a member.",
          "example": "!rps @Robin",
          "words": "rock paper scissors duel"
        },
        {
          "command": "poker",
          "does": "Opens a poker table in the channel.",
          "example": "!poker",
          "words": "cards texas holdem casino group"
        },
        {
          "command": "dm_challenge",
          "does": "Challenges a member to a duel, turn by turn.",
          "example": "!dm_challenge @Robin",
          "words": "deathmatch fight battle duel 1v1"
        },
        {
          "command": "farm",
          "does": "Your own chicken farm: collect eggs and grow.",
          "example": "!farm",
          "words": "chicken eggs idle"
        },
        {
          "command": "trivia",
          "does": "Asks a question, with a button for the answer.",
          "example": "!trivia",
          "words": "quiz question fun"
        },
        {
          "command": "games",
          "does": "Shows every game in one menu.",
          "example": "!games",
          "words": "play bored fun something minigame list"
        }
      ]
    },
    {
      "id": "bloons",
      "emoji": "🐵",
      "title": "Get help with Bloons",
      "blurb": "Towers, rounds, paragons and your own stats.",
      "commands": [
        {
          "command": "btd6",
          "does": "Opens the Bloons TD 6 menu.",
          "example": "!btd6",
          "words": "bloons ninja kiwi btd6 tower defense"
        },
        {
          "command": "btd6 ask",
          "does": "Answers a question about the game.",
          "example": "!btd6 ask which rounds have camo leads",
          "words": "bloons question"
        },
        {
          "command": "btd6 tower",
          "does": "Shows prices, upgrades and stats of a tower.",
          "example": "!btd6 tower dart monkey",
          "words": "bloons monkey upgrade price"
        },
        {
          "command": "btd6 income",
          "does": "Shows how much money rounds give.",
          "example": "!btd6 income 40 60",
          "words": "bloons cash round money"
        },
        {
          "command": "paragon",
          "does": "Calculates which degree your paragon gets.",
          "example": "!paragon",
          "words": "bloons degree"
        },
        {
          "command": "btd6 profile",
          "does": "Shows your own stats. Only you see them.",
          "example": "!btd6 profile",
          "words": "bloons stats my"
        }
      ]
    },
    {
      "id": "coins",
      "emoji": "🪙",
      "title": "Run a small economy",
      "blurb": "Coins to earn, spend and give away.",
      "commands": [
        {
          "command": "daily",
          "does": "Collects your coins for today.",
          "example": "!daily",
          "words": "money coins free claim streak every day"
        },
        {
          "command": "work",
          "does": "Choose a job and earn coins, once an hour.",
          "example": "!work",
          "words": "job money earn"
        },
        {
          "command": "balance",
          "does": "Shows how many coins you have.",
          "example": "!balance",
          "words": "money wallet bank coins how much"
        },
        {
          "command": "pay",
          "does": "Gives coins to someone else.",
          "example": "!pay @Robin 100",
          "words": "give send transfer money"
        },
        {
          "command": "shop",
          "does": "Shows what you can buy.",
          "example": "!shop",
          "words": "buy store items spend"
        }
      ]
    },
    {
      "id": "events",
      "emoji": "🎉",
      "title": "Organise something",
      "blurb": "Giveaways, sign-ups, polls and reminders.",
      "commands": [
        {
          "command": "giveaway start",
          "does": "Starts a giveaway. The bot draws the winner.",
          "example": "!giveaway start 2h 1 Steam gift card",
          "see": "A message with a button to enter. After two hours the bot picks one winner. Switch giveaways on first in !settings.",
          "words": "raffle prize win winner draw contest",
          "scene": "giveaway"
        },
        {
          "command": "signup",
          "does": "Asks who joins an event. Everyone sees the count.",
          "example": "!signup"
        },
        {
          "command": "poll",
          "does": "Asks the channel to vote.",
          "example": "!poll \"Movie night?\" Friday Saturday",
          "see": "A message where people vote with a number.",
          "words": "vote question choose survey"
        },
        {
          "command": "remind",
          "does": "Reminds you after a number of minutes.",
          "example": "!remind 30 pizza out of the oven",
          "see": "After 30 minutes the bot pings you.",
          "words": "reminder timer alarm later"
        },
        {
          "command": "counters",
          "does": "Shows member counts in the channel list.",
          "example": "!counters",
          "words": "member count number statistics channel name"
        },
        {
          "command": "speechlock add",
          "does": "Makes someone talk like a pirate, a gangster or in uwu for a while.",
          "example": "!speechlock add @Robin 10 pirate",
          "words": "speech funny voice pirate uwu gangster pig latin joke style uwulock"
        }
      ]
    },
    {
      "id": "ai",
      "emoji": "🤖",
      "title": "Talk to it",
      "blurb": "Optional AI answers. Off until you switch them on.",
      "commands": [
        {
          "command": "ai",
          "does": "Turns AI answers on or off and shows where the bot may answer.",
          "example": "!ai",
          "see": "A panel for administrators. AI can be wrong, and in a busy channel it can mix up who said what.",
          "words": "chat gpt chatgpt artificial intelligence answer talk conversation reply bot"
        }
      ]
    }
  ],
  "games": {
    "blackjack": {
      "command": "blackjack",
      "how_to": [
        "Type !blackjack 50 to bet 50 coins, or !blackjack @Robin to play a member.",
        "Press Hit for a card, Stand to stop.",
        "Closest to 21 wins. Over 21 loses."
      ],
      "text": "Beat the bot or another member to 21, for coins."
    },
    "fishing": {
      "command": "fish",
      "how_to": [
        "Type !fish to cast your line.",
        "Wait. When it bites, press the button quickly.",
        "See everything you caught with !fishlog."
      ],
      "text": "Cast a line, react when it bites, and collect every fish."
    },
    "mining": {
      "command": "mine",
      "text": "Walk through a mine, dig for ore and use what you find.",
      "how_to": [
        "Type !mine to enter the mine.",
        "Use the buttons to walk and dig.",
        "See what you found with !inventory."
      ]
    },
    "creature": {
      "command": "catch",
      "how_to": [
        "Type !catch to go looking.",
        "Press the button to try to catch what you find.",
        "See your collection with !dex."
      ],
      "text": "Go looking for creatures, catch them and fill your collection."
    },
    "casino": {
      "command": "poker",
      "how_to": [
        "Type !poker to open a table in the channel.",
        "Others press Join to take a seat.",
        "The bot deals, and everyone sees their own cards privately."
      ],
      "text": "A Texas Hold'em table in the channel, for several players.",
      "name": "Poker"
    },
    "deathmatch": {
      "command": "dm_challenge",
      "how_to": [
        "Type !dm_challenge @Robin.",
        "Robin accepts with a button.",
        "Take turns until one of you is out."
      ],
      "text": "Challenge a member and take turns until one of you is out."
    },
    "rps_tournament": {
      "command": "rps",
      "how_to": [
        "Type !rps to play the bot, or !rps @Robin for a member.",
        "Pick rock, paper or scissors.",
        "For a whole group, staff start a tournament with !rpsregister."
      ],
      "text": "Against the bot, a member, or the whole server in a tournament."
    },
    "farm": {
      "command": "farm",
      "how_to": [
        "Type !farm to see your farm.",
        "Come back later: hens lay eggs while you are away.",
        "Sell the eggs and buy more hens."
      ],
      "text": "Hens lay eggs while you are away. Sell them and buy more hens."
    },
    "counting": {
      "command": "count_rules",
      "how_to": [
        "Staff start a match, for example !start_match normal.",
        "Members count up in that channel, one number at a time.",
        "Type !count_rules in that channel to see how it is played."
      ],
      "text": "Count up together in one channel, from simple counting to number puzzles."
    },
    "adventure": {
      "command": "adventure",
      "how_to": [
        "Type !adventure, press New adventure and post the invitation.",
        "Up to four people pick a hero. Then the host presses Begin.",
        "Choose together what happens. The dice decide whether it works."
      ],
      "text": "Stories with choices, dice and fights, for one to four people."
    },
    "quiz": {
      "command": "quiz",
      "how_to": [
        "Type !quiz and pick a topic and a mode.",
        "Tap the answer you think is right before the time is up.",
        "To challenge a member or the whole channel, use the buttons in the same menu."
      ],
      "text": "Trivia, mythology, Bloons and Limbus questions. Play alone, against a member, or with the whole channel."
    },
    "chain": {
      "command": "chain create",
      "how_to": [
        "An administrator starts it with a channel and a word: !chain create #hug hug.",
        "In that channel only that word is allowed.",
        "The bot removes everything else, so the chain never breaks."
      ],
      "text": "A channel where only one word is allowed. Keep the chain going."
    }
  },
  "problems": [
    {
      "goal": "welcome",
      "emoji": "👋",
      "problem": "New people join and nobody says hello",
      "answer": "The bot greets everyone by name, with a picture card, and can give them their first role."
    },
    {
      "goal": "moderation",
      "emoji": "🛡️",
      "problem": "Spam and ads when you are not looking",
      "answer": "Filters remove spam, invite links and blocked words. Warnings add up, and the bot acts at the number you choose."
    },
    {
      "goal": "help-desk",
      "emoji": "🎫",
      "problem": "Questions disappear in the chat",
      "answer": "One button opens a private ticket with your staff. Nothing gets lost."
    },
    {
      "goal": "games",
      "emoji": "🎮",
      "problem": "The server has gone quiet",
      "answer": "Blackjack, fishing, duels, poker and more, right in the chat."
    },
    {
      "goal": "levels",
      "emoji": "⭐",
      "problem": "Regulars get nothing back",
      "answer": "Members earn levels by taking part, and can earn a role for it."
    },
    {
      "goal": "events",
      "emoji": "🎉",
      "problem": "Giveaways are a chore",
      "answer": "Members press Enter. The bot keeps the list and draws the winner."
    }
  ],
  "scenes": [
    {
      "scene": "welcome",
      "say": "",
      "label": "Someone joins",
      "note": "Robin just joined the server"
    },
    {
      "scene": "rank",
      "say": "!rank",
      "label": "!rank",
      "as": "Robin"
    },
    {
      "scene": "blackjack",
      "say": "!blackjack 50",
      "label": "!blackjack 50"
    },
    {
      "scene": "fish",
      "say": "!fish",
      "label": "!fish"
    },
    {
      "scene": "warn",
      "say": "!warn @Sam posting ads",
      "label": "!warn @Sam"
    },
    {
      "scene": "giveaway",
      "say": "!giveaway start 2h 1 Steam gift card",
      "label": "!giveaway"
    },
    {
      "scene": "help",
      "say": "!help",
      "label": "!help"
    }
  ],
  "helpers": {
    "btd6": {
      "command": "btd6",
      "how_to": [
        "Type !btd6 to open the menu.",
        "Pick a tower, a hero, a round or a live event.",
        "Or just ask: !btd6 ask how much money does round 60 give."
      ],
      "name": "Bloons TD 6",
      "text": "Ask about towers, heroes, rounds, paragons and live events, or look at your own stats."
    },
    "project_moon": {
      "command": "pm",
      "how_to": [
        "Type !pm to open the menu.",
        "Or look something up: !pm lookup burn."
      ],
      "name": "Limbus Company",
      "text": "Look up Sinners, Sins, status effects, damage types and E.G.O grades."
    }
  }
};

const PREVIEW = {
  "scenes": {
    "blackjack": {
      "bust": {
        "buttons": [
          {
            "label": "🔁 Play again",
            "next": "start",
            "style": "secondary"
          }
        ],
        "embed": {
          "color": "#e74c3c",
          "fields": [
            {
              "inline": false,
              "name": "Dealer (17)",
              "value": "10 ♦  7 ♣"
            },
            {
              "inline": false,
              "name": "Your hand (29)",
              "value": "8 ♠  5 ♥  7 ♥  9 ♦"
            },
            {
              "inline": true,
              "name": "Bet",
              "value": "**50** 🪙"
            },
            {
              "inline": false,
              "name": "💥 Bust — you lose!",
              "value": "-50 🪙"
            }
          ],
          "title": "🃏 Blackjack"
        }
      },
      "hit": {
        "buttons": [
          {
            "label": "👊 Hit",
            "next": "bust",
            "style": "success"
          },
          {
            "label": "✋ Stand",
            "next": "win",
            "style": "secondary"
          }
        ],
        "embed": {
          "color": "#2ecc71",
          "fields": [
            {
              "inline": false,
              "name": "Dealer (10+?)",
              "value": "10 ♦  ||?||"
            },
            {
              "inline": false,
              "name": "Your hand (20)",
              "value": "8 ♠  5 ♥  7 ♥"
            },
            {
              "inline": true,
              "name": "Bet",
              "value": "**50** 🪙"
            }
          ],
          "title": "🃏 Blackjack"
        }
      },
      "stand": {
        "buttons": [
          {
            "label": "🔁 Play again",
            "next": "start",
            "style": "secondary"
          }
        ],
        "embed": {
          "color": "#e74c3c",
          "fields": [
            {
              "inline": false,
              "name": "Dealer (17)",
              "value": "10 ♦  7 ♣"
            },
            {
              "inline": false,
              "name": "Your hand (13)",
              "value": "8 ♠  5 ♥"
            },
            {
              "inline": true,
              "name": "Bet",
              "value": "**50** 🪙"
            },
            {
              "inline": false,
              "name": "😞 Dealer wins.",
              "value": "-50 🪙"
            }
          ],
          "title": "🃏 Blackjack"
        }
      },
      "start": {
        "buttons": [
          {
            "label": "👊 Hit",
            "next": "hit",
            "style": "success"
          },
          {
            "label": "✋ Stand",
            "next": "stand",
            "style": "secondary"
          },
          {
            "label": "✌️ Double Down",
            "next": "",
            "style": "primary"
          }
        ],
        "embed": {
          "color": "#2ecc71",
          "fields": [
            {
              "inline": false,
              "name": "Dealer (10+?)",
              "value": "10 ♦  ||?||"
            },
            {
              "inline": false,
              "name": "Your hand (13)",
              "value": "8 ♠  5 ♥"
            },
            {
              "inline": true,
              "name": "Bet",
              "value": "**50** 🪙"
            }
          ],
          "title": "🃏 Blackjack"
        }
      },
      "win": {
        "buttons": [
          {
            "label": "🔁 Play again",
            "next": "start",
            "style": "secondary"
          }
        ],
        "embed": {
          "color": "#2ecc71",
          "fields": [
            {
              "inline": false,
              "name": "Dealer (17)",
              "value": "10 ♦  7 ♣"
            },
            {
              "inline": false,
              "name": "Your hand (20)",
              "value": "8 ♠  5 ♥  7 ♥"
            },
            {
              "inline": true,
              "name": "Bet",
              "value": "**50** 🪙"
            },
            {
              "inline": false,
              "name": "🎉 You win!",
              "value": "+50 🪙"
            }
          ],
          "title": "🃏 Blackjack"
        }
      }
    },
    "fish": {
      "bite": {
        "buttons": [
          {
            "label": "Reel it in!",
            "next": "caught",
            "style": "success"
          }
        ],
        "embed": {
          "color": "#2ecc71",
          "text": "🐟 **BITE!** Reel it in — quick!"
        }
      },
      "caught": {
        "buttons": [
          {
            "label": "🎣 Cast again",
            "next": "start",
            "style": "success"
          }
        ],
        "embed": {
          "color": "#2ecc71",
          "text": "You reeled in 🐟 a **Anchovy**!  (size 4 of 21)\n⚖️ It weighs **1.4 kg**. 🏅 **New personal best!**",
          "title": "🎣 Caught it!"
        }
      },
      "start": {
        "buttons": [
          {
            "label": "🎣 Waiting for a bite…",
            "next": "",
            "style": "secondary"
          }
        ],
        "embed": {
          "color": "#9b59b6",
          "footer": "🏖️ Shore · ⚡ 9/60 ▰▰▱▱▱▱▱▱▱▱",
          "text": "You cast a line from the shoreline… 🏖️\n*Watch the water — hit **Reel** the moment it bites, but not before!*"
        },
        "then": "bite"
      }
    },
    "giveaway": {
      "entered": {
        "buttons": [
          {
            "label": "🎉 Enter",
            "next": "",
            "style": "success"
          }
        ],
        "embed": {
          "color": "#eb459e",
          "footer": "Giveaway #7",
          "text": "**Steam gift card**\n\nClick **🎉 Enter** to join.\nEnds in 2 hours\nWinners: **1**\nHosted by @you\nEntries: **24**",
          "title": "🎉 Giveaway"
        }
      },
      "start": {
        "buttons": [
          {
            "label": "🎉 Enter",
            "next": "entered",
            "style": "success"
          }
        ],
        "embed": {
          "color": "#eb459e",
          "footer": "Giveaway #7",
          "text": "**Steam gift card**\n\nClick **🎉 Enter** to join.\nEnds in 2 hours\nWinners: **1**\nHosted by @you\nEntries: **23**",
          "title": "🎉 Giveaway"
        }
      }
    },
    "help": {
      "start": {
        "embed": {
          "color": "#3498db",
          "fields": [
            {
              "inline": false,
              "name": "🎮 Games",
              "value": "Game flows and tournaments.\n→ `!games`"
            },
            {
              "inline": false,
              "name": "🐵 Bloons TD 6",
              "value": "Bloons Tower Defense 6 assistant — lookups, strategy guidance, and round breakdowns.\n→ `!btd6`"
            },
            {
              "inline": false,
              "name": "💰 Economy",
              "value": "Currency, items, work, shop, and standings.\n→ `!economymenu`"
            },
            {
              "inline": false,
              "name": "🌱 Community",
              "value": "Progression, roles, and community activities.\n→ `!community`"
            },
            {
              "inline": false,
              "name": "🧰 Utility",
              "value": "Info, tools, and discovery commands.\n→ `!utilitymenu`"
            }
          ],
          "text": "Pick a category from the dropdown below.",
          "title": "📚 Help Menu"
        }
      }
    },
    "rank": {
      "start": {
        "embed": {
          "alt": "Robin: XP Rank #3, Level 12, Total XP 9480, Messages 1312, Coin Rank #5, Coins 2,750 earned",
          "color": "#3498db",
          "image": "rank.png",
          "title": "📊 Robin"
        }
      }
    },
    "warn": {
      "limit": {
        "text": "⚠️ @Sam warned (2/3). Reason: posting ads\n⚠️ @Sam warned (3/3). Reason: posting ads\n⏳ @Sam timed out for 10 minutes (3 warnings)."
      },
      "start": {
        "buttons": [
          {
            "label": "Warn Sam twice more",
            "next": "limit",
            "style": "try"
          }
        ],
        "text": "⚠️ @Sam warned (1/3). Reason: posting ads"
      }
    },
    "welcome": {
      "start": {
        "embed": {
          "alt": "Welcome card for Robin, member 128 of Treehouse",
          "color": "#2ecc71",
          "image": "welcome.jpg",
          "text": "👋 Welcome @Robin to **Treehouse**! You're member #128."
        }
      }
    }
  },
  "server": "Treehouse"
};

const MANAGE_URL = "";

function mkHistory(seed, badDays) {
  const out = [];
  for (let i = 0; i < 60; i++) {
    let s = "operational";
    if (badDays && badDays[i]) s = badDays[i];
    out.push(s);
  }
  return out;
}

/* lookup helpers */
const byCommand = (name) => COMMANDS.find((c) => c.name === name);
const byArea = (id) => AREAS.find((a) => a.id === id);
const byGame = (id) => GAMES.find((g) => g.id === id);
const commandsInArea = (id) => COMMANDS.filter((c) => c.area === id);
const byFeature = (key) => FEATURES.find((f) => f.key === key);
const featuresInArea = (id) => FEATURES.filter((f) => f.area === id);

window.SBDATA = { ICONS, AREAS, COMMANDS, GAMES, CHANGELOG, STATUS, byCommand, byArea, byGame, commandsInArea };
/* additive v2 families — v1's frozen app.js ignores these */
Object.assign(window.SBDATA, { FEATURES, BUILD, COUNTS, ADD_URL, GUIDE, PREVIEW, MANAGE_URL, byFeature, featuresInArea });
