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
    "id": "games",
    "name": "games",
    "icon": "gamepad",
    "color": "var(--g)",
    "title": "Games, ready to play",
    "tagline": "Quick, replayable fun that keeps members coming back.",
    "description": "A suite of games members can play right in chat — cards, dice, fishing, word games and more, with leaderboards and rewards.",
    "points": [
      "BTD6 Assistant",
      "Blackjack",
      "Casino",
      "Chicken Farm",
      "Counting"
    ]
  },
  {
    "id": "moderation",
    "name": "moderation",
    "icon": "shield",
    "color": "var(--sky)",
    "title": "Keep the peace, automatically",
    "tagline": "Keep your community healthy without the busywork.",
    "description": "Automatic and manual moderation with a full audit trail — automod, cleanup, image moderation and server security.",
    "points": [
      "Automod",
      "Cleanup",
      "Giveaways & Prizes",
      "Image moderation",
      "Moderation"
    ]
  },
  {
    "id": "economy",
    "name": "economy",
    "icon": "coin",
    "color": "var(--amber)",
    "title": "A living server economy",
    "tagline": "Currency, inventory and mining to keep members engaged.",
    "description": "An in-server economy: earn and spend currency, manage an inventory, and dig for resources with mining.",
    "points": [
      "Economy",
      "Inventory",
      "Mining",
      "Treasury"
    ]
  },
  {
    "id": "admin",
    "name": "admin",
    "icon": "cpu",
    "color": "var(--g-bright)",
    "title": "Run the bot with confidence",
    "tagline": "Settings, logs and control for server owners.",
    "description": "For administrators: every setting, the logs, and where the AI may answer.",
    "points": [
      "AI Platform",
      "Administration",
      "Diagnostics",
      "Server Logging",
      "Server Management"
    ]
  },
  {
    "id": "community",
    "name": "community",
    "icon": "comment",
    "color": "var(--pink)",
    "title": "Bring members together",
    "tagline": "Welcome, spotlight and celebrate your members.",
    "description": "Community-building tools: welcome flows, member spotlights and live server counters.",
    "points": [
      "Community",
      "Community Spotlight",
      "Event sign-ups",
      "Server Counters",
      "Support Tickets"
    ]
  },
  {
    "id": "progression",
    "name": "progression",
    "icon": "star",
    "color": "var(--indigo)",
    "title": "XP, ranks and leaderboards",
    "tagline": "Turn activity into status with XP and ranks.",
    "description": "Members earn XP for taking part, climb the ranks, and compete on server leaderboards.",
    "points": [
      "Karma",
      "Leaderboard",
      "XP & Levels"
    ]
  },
  {
    "id": "utility",
    "name": "utility",
    "icon": "wrench",
    "color": "var(--g)",
    "title": "The everyday toolkit",
    "tagline": "The little tools a busy server needs every day.",
    "description": "General-purpose quality-of-life commands and helpers, plus the help system that ties everything together.",
    "points": [
      "420",
      "General",
      "Help",
      "Speech styles",
      "Swear jar"
    ]
  },
  {
    "id": "management",
    "name": "management",
    "icon": "sliders",
    "color": "var(--sky)",
    "title": "Shape your server",
    "tagline": "Channels and roles, managed from chat.",
    "description": "Server-shaping commands for channels and roles — structure your space without leaving Discord.",
    "points": [
      "Channels",
      "Roles",
      "More commands grouped under this area"
    ]
  },
  {
    "id": "other",
    "name": "more",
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
    "area": "moderation",
    "feature": "proof_channel",
    "status": "finished",
    "summary": "Lets a winner into the #proof channel to post proof.",
    "description": "Lets a winner into the #proof channel to post proof.",
    "usage": "+prize @winner",
    "aliases": [],
    "permissions": "Members with Manage Channels",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "-prize",
    "area": "moderation",
    "feature": "proof_channel",
    "status": "finished",
    "summary": "Ends a winner's turn in #proof and puts the channel back as it was.",
    "description": "Ends a winner's turn in #proof and puts the channel back as it was.",
    "usage": "-prize",
    "aliases": [],
    "permissions": "Members with Manage Channels",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "420",
    "area": "utility",
    "feature": "four_twenty",
    "status": "finished",
    "summary": "Opens the 420 page: wisdom and number facts.",
    "description": "Opens the 420 page: wisdom and number facts.",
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
    "area": "admin",
    "feature": "admin",
    "status": "in-progress",
    "summary": "Opens everything for administrators.",
    "description": "Opens everything for administrators.",
    "usage": "/admin",
    "aliases": [],
    "permissions": "Administrators",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "adminmenu",
    "area": "admin",
    "feature": "admin",
    "status": "in-progress",
    "summary": "Opens everything for administrators.",
    "description": "Opens everything for administrators.",
    "usage": "!adminmenu",
    "aliases": [],
    "permissions": "Administrators",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "ai",
    "area": "admin",
    "feature": "ai",
    "status": "in-progress",
    "summary": "Opens the menu for AI answers.",
    "description": "Opens the menu for AI answers.",
    "usage": "!ai",
    "aliases": [],
    "permissions": "Administrators",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "ai forget",
    "area": "admin",
    "feature": "ai",
    "status": "in-progress",
    "summary": "Makes the AI forget the conversation in this channel.",
    "description": "Makes the AI forget the conversation in this channel.",
    "usage": "!ai forget",
    "aliases": [],
    "permissions": "Administrators",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "ai policy",
    "area": "admin",
    "feature": "ai",
    "status": "in-progress",
    "summary": "Shows whether the AI may answer in a channel, and which setting decides that.",
    "description": "Shows whether the AI may answer in a channel, and which setting decides that.",
    "usage": "!ai policy",
    "aliases": [],
    "permissions": "Administrators",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "ai settings",
    "area": "admin",
    "feature": "ai",
    "status": "in-progress",
    "summary": "Opens the settings for AI answers.",
    "description": "Opens the settings for AI answers.",
    "usage": "!ai settings",
    "aliases": [],
    "permissions": "Administrators",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "ai status",
    "area": "admin",
    "feature": "ai",
    "status": "in-progress",
    "summary": "Shows whether the AI is available and working.",
    "description": "Shows whether the AI is available and working.",
    "usage": "!ai status",
    "aliases": [],
    "permissions": "Administrators",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "ai why-no-response",
    "area": "admin",
    "feature": "ai",
    "status": "in-progress",
    "summary": "Shows why the AI did not answer lately.",
    "description": "Shows why the AI did not answer lately.",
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
    "usage": "!ascend",
    "aliases": [],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "assignroles",
    "area": "management",
    "feature": "role",
    "status": "in-progress",
    "summary": "Gives everyone the roles they have earned by time in the server, right now.",
    "description": "Gives everyone the roles they have earned by time in the server, right now.",
    "usage": "!assignroles",
    "aliases": [],
    "permissions": "Administrators",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "automod",
    "area": "moderation",
    "feature": "automod",
    "status": "in-progress",
    "summary": "Shows how the spam filters are set, with a button to change them.",
    "description": "Shows how the spam filters are set, with a button to change them.",
    "usage": "!automod",
    "aliases": [],
    "permissions": "Members with Manage Server",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "avatar",
    "area": "utility",
    "feature": "utility",
    "status": "finished",
    "summary": "Shows someone's profile picture.",
    "description": "Shows someone's profile picture.",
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
    "area": "economy",
    "feature": "economy",
    "status": "in-progress",
    "summary": "Shows how many coins you or another member has.",
    "description": "Shows how many coins you or another member has.",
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
    "area": "moderation",
    "feature": "moderation",
    "status": "in-progress",
    "summary": "Bans a member from the server.",
    "description": "Bans a member from the server.",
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
    "area": "utility",
    "feature": "utility",
    "status": "finished",
    "summary": "Shows how many servers the bot is in, how long it has been on, its speed and its version.",
    "description": "Shows how many servers the bot is in, how long it has been on, its speed and its version.",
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
    "area": "utility",
    "feature": "btd6",
    "status": "in-progress",
    "summary": "Opens the Bloons TD 6 menu: towers, rounds, events and your stats.",
    "description": "Opens the Bloons TD 6 menu: towers, rounds, events and your stats.",
    "usage": "!btd6",
    "aliases": [],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "btd6 ask",
    "area": "utility",
    "feature": "btd6",
    "status": "in-progress",
    "summary": "Answers a question about Bloons TD 6.",
    "description": "Answers a question about Bloons TD 6.",
    "usage": "!btd6 ask",
    "aliases": [],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "btd6 ct",
    "area": "utility",
    "feature": "btd6",
    "status": "in-progress",
    "summary": "Shows the current Contested Territory events and their relic tiles.",
    "description": "Shows the current Contested Territory events and their relic tiles.",
    "usage": "!btd6 ct",
    "aliases": [],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "btd6 ctteam",
    "area": "utility",
    "feature": "btd6",
    "status": "in-progress",
    "summary": "Shows how this server's Contested Territory team is doing. Members with Manage Server can set the team.",
    "description": "Shows how this server's Contested Territory team is doing. Members with Manage Server can set the team.",
    "usage": "!btd6 ctteam",
    "aliases": [],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "btd6 estimate",
    "area": "utility",
    "feature": "btd6",
    "status": "in-progress",
    "summary": "Estimates whether a tower can beat a boss, or which towers work well against it.",
    "description": "Estimates whether a tower can beat a boss, or which towers work well against it.",
    "usage": "!btd6 estimate",
    "aliases": [],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "btd6 events",
    "area": "utility",
    "feature": "btd6",
    "status": "in-progress",
    "summary": "Shows live Bloons events and their leaderboards.",
    "description": "Shows live Bloons events and their leaderboards.",
    "usage": "!btd6 events",
    "aliases": [],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "btd6 events event",
    "area": "utility",
    "feature": "btd6",
    "status": "in-progress",
    "summary": "Shows one event, with the towers you may use.",
    "description": "Shows one event, with the towers you may use.",
    "usage": "!btd6 events event",
    "aliases": [],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "btd6 events leaderboard",
    "area": "utility",
    "feature": "btd6",
    "status": "in-progress",
    "summary": "Shows the top players of a race or boss event. The newest one, unless you pick another.",
    "description": "Shows the top players of a race or boss event. The newest one, unless you pick another.",
    "usage": "!btd6 events leaderboard",
    "aliases": [],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "btd6 events live",
    "area": "utility",
    "feature": "btd6",
    "status": "in-progress",
    "summary": "Shows recent events: races, bosses, Contested Territory or odysseys.",
    "description": "Shows recent events: races, bosses, Contested Territory or odysseys.",
    "usage": "!btd6 events live",
    "aliases": [],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "btd6 hero",
    "area": "utility",
    "feature": "btd6",
    "status": "in-progress",
    "summary": "Shows a hero: price, levels and abilities.",
    "description": "Shows a hero: price, levels and abilities.",
    "usage": "!btd6 hero",
    "aliases": [],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "btd6 income",
    "area": "utility",
    "feature": "btd6",
    "status": "in-progress",
    "summary": "Shows how much money a round, or a range of rounds, gives.",
    "description": "Shows how much money a round, or a range of rounds, gives.",
    "usage": "!btd6 income",
    "aliases": [],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "btd6 profile",
    "area": "utility",
    "feature": "btd6",
    "status": "in-progress",
    "summary": "Shows your own Bloons stats. You enter your key in a private form.",
    "description": "Shows your own Bloons stats. You enter your key in a private form.",
    "usage": "!btd6 profile",
    "aliases": [],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "btd6 rbe",
    "area": "utility",
    "feature": "btd6",
    "status": "in-progress",
    "summary": "Shows how many pops it takes to clear a round, or a range of rounds.",
    "description": "Shows how many pops it takes to clear a round, or a range of rounds.",
    "usage": "!btd6 rbe",
    "aliases": [],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "btd6 relic",
    "area": "utility",
    "feature": "btd6",
    "status": "in-progress",
    "summary": "Shows what a Contested Territory relic does and which tile it is on. Short names work too, like SMS.",
    "description": "Shows what a Contested Territory relic does and which tile it is on. Short names work too, like SMS.",
    "usage": "!btd6 relic",
    "aliases": [],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "btd6 round",
    "area": "utility",
    "feature": "btd6",
    "status": "in-progress",
    "summary": "Shows what a round sends, or compares a range of rounds.",
    "description": "Shows what a round sends, or compares a range of rounds.",
    "usage": "!btd6 round",
    "aliases": [],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "btd6 status",
    "area": "utility",
    "feature": "btd6",
    "status": "in-progress",
    "summary": "Shows which Bloons data the bot has and how new it is.",
    "description": "Shows which Bloons data the bot has and how new it is.",
    "usage": "!btd6 status",
    "aliases": [],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "btd6 strat",
    "area": "utility",
    "feature": "btd6",
    "status": "in-progress",
    "summary": "Strategies from members: look, send in or review.",
    "description": "Strategies from members: look, send in or review.",
    "usage": "!btd6 strat",
    "aliases": [],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "btd6 strat browse",
    "area": "utility",
    "feature": "btd6",
    "status": "in-progress",
    "summary": "Shows the strategies members have shared.",
    "description": "Shows the strategies members have shared.",
    "usage": "!btd6 strat browse",
    "aliases": [],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "btd6 strat mine",
    "area": "utility",
    "feature": "btd6",
    "status": "in-progress",
    "summary": "Lists the strategies you sent in.",
    "description": "Lists the strategies you sent in.",
    "usage": "!btd6 strat mine",
    "aliases": [],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "btd6 strat pending",
    "area": "utility",
    "feature": "btd6",
    "status": "in-progress",
    "summary": "Lists strategies waiting for staff.",
    "description": "Lists strategies waiting for staff.",
    "usage": "!btd6 strat pending",
    "aliases": [],
    "permissions": "Members with Manage Server",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "btd6 strat strategies",
    "area": "utility",
    "feature": "btd6",
    "status": "in-progress",
    "summary": "Lists the strategies in this server.",
    "description": "Lists the strategies in this server.",
    "usage": "!btd6 strat strategies",
    "aliases": [],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "btd6 strat strategy",
    "area": "utility",
    "feature": "btd6",
    "status": "in-progress",
    "summary": "Shows one strategy in full.",
    "description": "Shows one strategy in full.",
    "usage": "!btd6 strat strategy",
    "aliases": [],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "btd6 strat submit",
    "area": "utility",
    "feature": "btd6",
    "status": "in-progress",
    "summary": "Send in your own strategy.",
    "description": "Send in your own strategy.",
    "usage": "!btd6 strat submit",
    "aliases": [],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "btd6 tower",
    "area": "utility",
    "feature": "btd6",
    "status": "in-progress",
    "summary": "Shows a tower: prices, upgrades and stats.",
    "description": "Shows a tower: prices, upgrades and stats.",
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
    "summary": "Makes something from the materials you have. Without a name, you see everything you can make.",
    "description": "Makes something from the materials you have. Without a name, you see everything you can make.",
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
    "summary": "Shows what you can make right now with what you have.",
    "description": "Shows what you can make right now with what you have.",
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
    "summary": "Shows everything you can make, and what it costs.",
    "description": "Shows everything you can make, and what it costs.",
    "usage": "!buildlist",
    "aliases": [],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "bulkcreate",
    "area": "management",
    "feature": "channel",
    "status": "in-progress",
    "summary": "Makes several channels at once.",
    "description": "Makes several channels at once.",
    "usage": "!bulkcreate <ch1> [ch2...] [category]",
    "aliases": [],
    "permissions": "Administrators",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "bulkdelete",
    "area": "management",
    "feature": "channel",
    "status": "in-progress",
    "summary": "Deletes several channels at once, by name or by a word in their name.",
    "description": "Deletes several channels at once, by name or by a word in their name.",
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
    "area": "management",
    "feature": "channel",
    "status": "in-progress",
    "summary": "Shows the details of a channel.",
    "description": "Shows the details of a channel.",
    "usage": "!channelinfo <name|id>",
    "aliases": [],
    "permissions": "Administrators",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "channelmenu",
    "area": "management",
    "feature": "channel",
    "status": "in-progress",
    "summary": "Opens the menu for channels.",
    "description": "Opens the menu for channels.",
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
    "summary": "Shows your mining character: gear, place in the mine, stats and wealth.",
    "description": "Shows your mining character: gear, place in the mine, stats and wealth.",
    "usage": "!character",
    "aliases": [
      "profile",
      "char"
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
    "usage": "!chop",
    "aliases": [],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "cleanup",
    "area": "moderation",
    "feature": "cleanup",
    "status": "finished",
    "summary": "Opens everything for cleaning up messages.",
    "description": "Opens everything for cleaning up messages.",
    "usage": "!cleanup",
    "aliases": [],
    "permissions": "Administrators",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "cleanuphistory",
    "area": "moderation",
    "feature": "cleanup",
    "status": "finished",
    "summary": "Deletes messages of one kind from this channel, such as spam, links, attachments, old commands or messages with a certain word.",
    "description": "Deletes messages of one kind from this channel, such as spam, links, attachments, old commands or messages with a certain word.",
    "usage": "!cleanuphistory",
    "aliases": [],
    "permissions": "Members with Manage Messages",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "clear",
    "area": "utility",
    "feature": "utility",
    "status": "finished",
    "summary": "Deletes the latest messages in this channel, up to 100. Without a number, it deletes 5.",
    "description": "Deletes the latest messages in this channel, up to 100. Without a number, it deletes 5.",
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
    "area": "moderation",
    "feature": "moderation",
    "status": "in-progress",
    "summary": "Removes all warnings of a member.",
    "description": "Removes all warnings of a member.",
    "usage": "!clearwarnings",
    "aliases": [],
    "permissions": "Moderators",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "clone",
    "area": "management",
    "feature": "channel",
    "status": "in-progress",
    "summary": "Copies a channel under a new name.",
    "description": "Copies a channel under a new name.",
    "usage": "!clone <name|id> <new_name>",
    "aliases": [],
    "permissions": "Administrators",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "community",
    "area": "community",
    "feature": "community",
    "status": "in-progress",
    "summary": "Opens the community menu: levels, roles and activities.",
    "description": "Opens the community menu: levels, roles and activities.",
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
    "area": "community",
    "feature": "counters",
    "status": "in-progress",
    "summary": "Picks a ready-made style for the member count channels. Without a name, you see the styles.",
    "description": "Picks a ready-made style for the member count channels. Without a name, you see the styles.",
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
    "area": "community",
    "feature": "counters",
    "status": "in-progress",
    "summary": "Shows the member count channels and how they are set.",
    "description": "Shows the member count channels and how they are set.",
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
    "area": "management",
    "feature": "channel",
    "status": "in-progress",
    "summary": "Makes a channel, and sets whether a role can see it.",
    "description": "Makes a channel, and sets whether a role can see it.",
    "usage": "!create <name> <@role> <True/False> [category]",
    "aliases": [],
    "permissions": "Administrators",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "createrole",
    "area": "management",
    "feature": "role",
    "status": "in-progress",
    "summary": "Makes a new role. The menu in !roles can do this too.",
    "description": "Makes a new role. The menu in !roles can do this too.",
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
    "area": "economy",
    "feature": "economy",
    "status": "in-progress",
    "summary": "Collect your daily reward. Come back every day for better chances.",
    "description": "Collect your daily reward. Come back every day for better chances.",
    "usage": "!daily",
    "aliases": [],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "del",
    "area": "management",
    "feature": "channel",
    "status": "in-progress",
    "summary": "Deletes a channel.",
    "description": "Deletes a channel.",
    "usage": "!del <name|id>",
    "aliases": [],
    "permissions": "Administrators",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "deleterole",
    "area": "management",
    "feature": "role",
    "status": "in-progress",
    "summary": "Deletes a role.",
    "description": "Deletes a role.",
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
    "summary": "Challenge a member to a duel. Without a name, the menu opens, where you can also fight the bot.",
    "description": "Challenge a member to a duel. Without a name, the menu opens, where you can also fight the bot.",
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
    "summary": "Explains how a Deathmatch duel works.",
    "description": "Explains how a Deathmatch duel works.",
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
    "area": "economy",
    "feature": "economy",
    "status": "in-progress",
    "summary": "Opens the coin menu: daily, work, shop and balance.",
    "description": "Opens the coin menu: daily, work, shop and balance.",
    "usage": "/economy",
    "aliases": [],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "economymenu",
    "area": "economy",
    "feature": "economy",
    "status": "in-progress",
    "summary": "Opens the coin menu.",
    "description": "Opens the coin menu.",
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
    "area": "utility",
    "feature": "general",
    "status": "finished",
    "summary": "Ask the Magic 8-Ball a question with yes or no as the answer.",
    "description": "Ask the Magic 8-Ball a question with yes or no as the answer.",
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
    "usage": "!equip",
    "aliases": [],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "evt",
    "area": "management",
    "feature": "channel",
    "status": "in-progress",
    "summary": "Makes or deletes a channel for an event.",
    "description": "Makes or deletes a channel for an event.",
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
    "usage": "!explore",
    "aliases": [],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "fact",
    "area": "utility",
    "feature": "general",
    "status": "finished",
    "summary": "Tells a random fact.",
    "description": "Tells a random fact.",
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
    "name": "forecast",
    "area": "games",
    "feature": "fishing",
    "status": "in-progress",
    "summary": "Shows today's fishing weather and what it does to your catch. It is the same for everyone.",
    "description": "Shows today's fishing weather and what it does to your catch. It is the same for everyone.",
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
    "usage": "!gear",
    "aliases": [],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "generalmenu",
    "area": "utility",
    "feature": "general",
    "status": "finished",
    "summary": "Opens the menu with general commands.",
    "description": "Opens the menu with general commands.",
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
    "usage": "!giveaway start <duration> [winners] <prize>",
    "aliases": [],
    "permissions": "Members with Manage Channels",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "givexp",
    "area": "progression",
    "feature": "xp",
    "status": "finished",
    "summary": "Gives XP to a member.",
    "description": "Gives XP to a member.",
    "usage": "!givexp",
    "aliases": [],
    "permissions": "Administrators",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "greet",
    "area": "utility",
    "feature": "general",
    "status": "finished",
    "summary": "The bot says hello to you.",
    "description": "The bot says hello to you.",
    "usage": "!greet",
    "aliases": [],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "help",
    "area": "utility",
    "feature": "help",
    "status": "finished",
    "summary": "Shows what the bot can do. Add what you want, like: !help block a word.",
    "description": "Shows what the bot can do. Add what you want, like: !help block a word.",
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
    "usage": "!home",
    "aliases": [],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "imagemod",
    "area": "moderation",
    "feature": "image_moderation",
    "status": "in-progress",
    "summary": "Shows how the picture check is set, with buttons to change or test it.",
    "description": "Shows how the picture check is set, with buttons to change or test it.",
    "usage": "!imagemod",
    "aliases": [],
    "permissions": "Members with Manage Server",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "info",
    "area": "utility",
    "feature": "utility",
    "status": "finished",
    "summary": "Shows information about the server or a member.",
    "description": "Shows information about the server or a member.",
    "usage": "!info [server|user] [@mention]",
    "aliases": [],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "inventory",
    "area": "economy",
    "feature": "inventory",
    "status": "in-progress",
    "summary": "Shows everything you own.",
    "description": "Shows everything you own.",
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
    "area": "utility",
    "feature": "utility",
    "status": "finished",
    "summary": "Makes an invite link that works once.",
    "description": "Makes an invite link that works once.",
    "usage": "!invite",
    "aliases": [],
    "permissions": "Members who may make invites",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "joblist",
    "area": "economy",
    "feature": "economy",
    "status": "in-progress",
    "summary": "Shows all jobs, what you need for them and how good you are at each.",
    "description": "Shows all jobs, what you need for them and how good you are at each.",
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
    "area": "utility",
    "feature": "general",
    "status": "finished",
    "summary": "Tells a random joke.",
    "description": "Tells a random joke.",
    "usage": "!joke",
    "aliases": [],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "karma",
    "area": "progression",
    "feature": "karma",
    "status": "in-progress",
    "summary": "Shows how much karma you or another member has.",
    "description": "Shows how much karma you or another member has.",
    "usage": "!karma [@user]",
    "aliases": [],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "karma add",
    "area": "progression",
    "feature": "karma",
    "status": "in-progress",
    "summary": "Gives a member a karma point, just like !thanks.",
    "description": "Gives a member a karma point, just like !thanks.",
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
    "area": "moderation",
    "feature": "moderation",
    "status": "in-progress",
    "summary": "Removes a member from the server. They can come back with a new invite.",
    "description": "Removes a member from the server. They can come back with a new invite.",
    "usage": "!kick",
    "aliases": [],
    "permissions": "Moderators",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "leaderboard",
    "area": "progression",
    "feature": "leaderboard",
    "status": "in-progress",
    "summary": "Shows who is on top. Pick XP, coins or a game.",
    "description": "Shows who is on top. Pick XP, coins or a game.",
    "usage": "!leaderboard [xp|coins|mining|fishing|farm|deathmatch|rps|counting]",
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
    "examples": [
      "!minelb",
      "!dm_lb",
      "!rpslb",
      "!farmlb",
      "!countlb"
    ],
    "planned": []
  },
  {
    "name": "list",
    "area": "management",
    "feature": "channel",
    "status": "in-progress",
    "summary": "Shows all categories and channels.",
    "description": "Shows all categories and channels.",
    "usage": "!list",
    "aliases": [],
    "permissions": "Administrators",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "listreactroles",
    "area": "management",
    "feature": "role",
    "status": "in-progress",
    "summary": "Shows all messages where members get a role by reacting.",
    "description": "Shows all messages where members get a role by reacting.",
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
    "area": "management",
    "feature": "channel",
    "status": "in-progress",
    "summary": "Closes a channel: members can read, but not write.",
    "description": "Closes a channel: members can read, but not write.",
    "usage": "!lock <name|id>",
    "aliases": [],
    "permissions": "Administrators",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "logging",
    "area": "admin",
    "feature": "logging",
    "status": "in-progress",
    "summary": "Opens the menu for the logs.",
    "description": "Opens the menu for the logs.",
    "usage": "!logging",
    "aliases": [],
    "permissions": "Administrators",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "logging create",
    "area": "admin",
    "feature": "logging",
    "status": "in-progress",
    "summary": "Makes a new log channel. You see it first and then confirm.",
    "description": "Makes a new log channel. You see it first and then confirm.",
    "usage": "!logging create",
    "aliases": [],
    "permissions": "Administrators",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "logging routes",
    "area": "admin",
    "feature": "logging",
    "status": "in-progress",
    "summary": "Shows which kind of log goes to which channel, with buttons to change it.",
    "description": "Shows which kind of log goes to which channel, with buttons to change it.",
    "usage": "!logging routes",
    "aliases": [],
    "permissions": "Administrators",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "logging set",
    "area": "admin",
    "feature": "logging",
    "status": "in-progress",
    "summary": "Picks the channel for one kind of log.",
    "description": "Picks the channel for one kind of log.",
    "usage": "!logging set",
    "aliases": [],
    "permissions": "Administrators",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "logging status",
    "area": "admin",
    "feature": "logging",
    "status": "in-progress",
    "summary": "Shows what is written down, and where.",
    "description": "Shows what is written down, and where.",
    "usage": "!logging status",
    "aliases": [],
    "permissions": "Administrators",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "logging test",
    "area": "admin",
    "feature": "logging",
    "status": "in-progress",
    "summary": "Sends a test message to the log channel.",
    "description": "Sends a test message to the log channel.",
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
    "usage": "!market",
    "aliases": [],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "membercount",
    "area": "utility",
    "feature": "utility",
    "status": "finished",
    "summary": "Shows how many people and bots are in the server.",
    "description": "Shows how many people and bots are in the server.",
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
    "summary": "Shows how many items you have, how deep you have been and your level.",
    "description": "Shows how many items you have, how deep you have been and your level.",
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
    "area": "moderation",
    "feature": "moderation",
    "status": "in-progress",
    "summary": "Opens everything for moderators.",
    "description": "Opens everything for moderators.",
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
    "area": "moderation",
    "feature": "moderation",
    "status": "in-progress",
    "summary": "Shows the last 10 warnings, timeouts, kicks and bans of a member.",
    "description": "Shows the last 10 warnings, timeouts, kicks and bans of a member.",
    "usage": "!modlogs",
    "aliases": [],
    "permissions": "Moderators",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "modmenu",
    "area": "moderation",
    "feature": "moderation",
    "status": "in-progress",
    "summary": "Opens the moderation menu.",
    "description": "Opens the moderation menu.",
    "usage": "!modmenu",
    "aliases": [],
    "permissions": "Moderators",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "motivate",
    "area": "utility",
    "feature": "general",
    "status": "finished",
    "summary": "Sends you some encouragement.",
    "description": "Sends you some encouragement.",
    "usage": "!motivate",
    "aliases": [],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "move",
    "area": "management",
    "feature": "channel",
    "status": "in-progress",
    "summary": "Moves a channel to another category.",
    "description": "Moves a channel to another category.",
    "usage": "!move <channel name|id> <category name|id>",
    "aliases": [],
    "permissions": "Administrators",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "myprofile",
    "area": "utility",
    "feature": "utility",
    "status": "finished",
    "summary": "Shows your profile in this server: what you take part in and your preferences.",
    "description": "Shows your profile in this server: what you take part in and your preferences.",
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
    "usage": "!paragon",
    "aliases": [],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "pay",
    "area": "economy",
    "feature": "economy",
    "status": "in-progress",
    "summary": "Sends some of your coins to another member.",
    "description": "Sends some of your coins to another member.",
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
    "area": "management",
    "feature": "channel",
    "status": "in-progress",
    "summary": "Sets whether a role may write in a channel.",
    "description": "Sets whether a role may write in a channel.",
    "usage": "!permissions <name|id> <@role> <allow/deny>",
    "aliases": [],
    "permissions": "Administrators",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "ping",
    "area": "utility",
    "feature": "utility",
    "status": "finished",
    "summary": "Shows how fast the bot reacts.",
    "description": "Shows how fast the bot reacts.",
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
    "area": "utility",
    "feature": "project_moon",
    "status": "in-progress",
    "summary": "Opens the Limbus Company menu.",
    "description": "Opens the Limbus Company menu.",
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
    "area": "utility",
    "feature": "project_moon",
    "status": "in-progress",
    "summary": "Explains a damage type: Slash, Pierce or Blunt. Without a name, you see them all.",
    "description": "Explains a damage type: Slash, Pierce or Blunt. Without a name, you see them all.",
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
    "area": "utility",
    "feature": "project_moon",
    "status": "in-progress",
    "summary": "Explains an E.G.O grade, from ZAYIN to ALEPH. Without a name, you see them all.",
    "description": "Explains an E.G.O grade, from ZAYIN to ALEPH. Without a name, you see them all.",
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
    "area": "utility",
    "feature": "project_moon",
    "status": "in-progress",
    "summary": "Shows a whole list: Sinners, Sins, damage types, E.G.O grades or status effects.",
    "description": "Shows a whole list: Sinners, Sins, damage types, E.G.O grades or status effects.",
    "usage": "!pm list",
    "aliases": [],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "pm lookup",
    "area": "utility",
    "feature": "project_moon",
    "status": "in-progress",
    "summary": "Looks up any Limbus Company name or word.",
    "description": "Looks up any Limbus Company name or word.",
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
    "area": "utility",
    "feature": "project_moon",
    "status": "in-progress",
    "summary": "Explains a part of combat, such as Clash, Speed or Sanity. Without a name, you see them all.",
    "description": "Explains a part of combat, such as Clash, Speed or Sanity. Without a name, you see them all.",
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
    "area": "utility",
    "feature": "project_moon",
    "status": "in-progress",
    "summary": "Shows which book each Sinner comes from.",
    "description": "Shows which book each Sinner comes from.",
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
    "area": "utility",
    "feature": "project_moon",
    "status": "in-progress",
    "summary": "Explains one of the 7 Sins. Without a name, you see them all.",
    "description": "Explains one of the 7 Sins. Without a name, you see them all.",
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
    "area": "utility",
    "feature": "project_moon",
    "status": "in-progress",
    "summary": "Shows one of the 12 Sinners. Without a name, you see them all.",
    "description": "Shows one of the 12 Sinners. Without a name, you see them all.",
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
    "area": "utility",
    "feature": "project_moon",
    "status": "in-progress",
    "summary": "Explains a status effect, such as Burn, Bleed or Sinking. Without a name, you see them all.",
    "description": "Explains a status effect, such as Burn, Bleed or Sinking. Without a name, you see them all.",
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
    "area": "utility",
    "feature": "utility",
    "status": "finished",
    "summary": "Starts a poll with 2 to 10 answers. Members vote by reacting.",
    "description": "Starts a poll with 2 to 10 answers. Members vote by reacting.",
    "usage": "!poll",
    "aliases": [],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "prizemenu",
    "area": "moderation",
    "feature": "proof_channel",
    "status": "finished",
    "summary": "Opens the menu for prize channels.",
    "description": "Opens the menu for prize channels.",
    "usage": "!prizemenu",
    "aliases": [],
    "permissions": "Members with Manage Channels",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "prizestatus",
    "area": "moderation",
    "feature": "proof_channel",
    "status": "finished",
    "summary": "Shows who can see and write in #proof right now.",
    "description": "Shows who can see and write in #proof right now.",
    "usage": "!prizestatus",
    "aliases": [],
    "permissions": "Members with Manage Channels",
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
    "usage": "!quickcraft",
    "aliases": [],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "quote",
    "area": "utility",
    "feature": "general",
    "status": "finished",
    "summary": "Sends a random famous quote.",
    "description": "Sends a random famous quote.",
    "usage": "!quote",
    "aliases": [],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "rank",
    "area": "progression",
    "feature": "xp",
    "status": "finished",
    "summary": "Shows your place in XP and coins. Add a game or a member to see that instead.",
    "description": "Shows your place in XP and coins. Add a game or a member to see that instead.",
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
    "area": "management",
    "feature": "role",
    "status": "in-progress",
    "summary": "Gives members a role when they react to a message with an emoji.",
    "description": "Gives members a role when they react to a message with an emoji.",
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
    "area": "utility",
    "feature": "utility",
    "status": "finished",
    "summary": "Reminds you of something after the number of minutes you choose.",
    "description": "Reminds you of something after the number of minutes you choose.",
    "usage": "!remind <minutes> <message>",
    "aliases": [],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "removereactrole",
    "area": "management",
    "feature": "role",
    "status": "in-progress",
    "summary": "Stops giving a role for an emoji on a message.",
    "description": "Stops giving a role for an emoji on a message.",
    "usage": "!removereactrole <message_id> <emoji>",
    "aliases": [],
    "permissions": "Members with Manage Roles",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "rename",
    "area": "management",
    "feature": "channel",
    "status": "in-progress",
    "summary": "Gives a channel a new name.",
    "description": "Gives a channel a new name.",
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
    "usage": "!reset_inventory",
    "aliases": [],
    "permissions": "Staff",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "resetxp",
    "area": "progression",
    "feature": "xp",
    "status": "finished",
    "summary": "Sets a member's XP back to zero.",
    "description": "Sets a member's XP back to zero.",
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
    "area": "management",
    "feature": "role",
    "status": "in-progress",
    "summary": "Opens the role menu.",
    "description": "Opens the role menu.",
    "usage": "!rolecreator",
    "aliases": [],
    "permissions": "Members with Manage Roles",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "roleinfo",
    "area": "management",
    "feature": "role",
    "status": "in-progress",
    "summary": "Shows the details of a role.",
    "description": "Shows the details of a role.",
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
    "area": "management",
    "feature": "role",
    "status": "in-progress",
    "summary": "Makes a menu where members pick their own roles.",
    "description": "Makes a menu where members pick their own roles.",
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
    "area": "management",
    "feature": "role",
    "status": "in-progress",
    "summary": "Opens the menu for roles.",
    "description": "Opens the menu for roles.",
    "usage": "!roles",
    "aliases": [],
    "permissions": "Administrators",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "rolesettings",
    "area": "management",
    "feature": "role",
    "status": "in-progress",
    "summary": "Opens the role menu.",
    "description": "Opens the role menu.",
    "usage": "!rolesettings",
    "aliases": [],
    "permissions": "Administrators",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "rps",
    "area": "games",
    "feature": "rps_tournament",
    "status": "in-progress",
    "summary": "Play Rock Paper Scissors against the bot or a member, with or without a bet.",
    "description": "Play Rock Paper Scissors against the bot or a member, with or without a bet.",
    "usage": "!rps [bet] or !rps @player [bet]",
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
    "summary": "Play a whole Rock Paper Scissors match against the bot.",
    "description": "Play a whole Rock Paper Scissors match against the bot.",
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
    "summary": "Lets two players in the tournament play against each other.",
    "description": "Lets two players in the tournament play against each other.",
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
    "summary": "Opens the sign-up for a Rock Paper Scissors tournament. Members join by reacting.",
    "description": "Opens the sign-up for a Rock Paper Scissors tournament. Members join by reacting.",
    "usage": "!rpsregister [@role] [entry_fee]",
    "aliases": [
      "rpsreg"
    ],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "rpssettings",
    "area": "games",
    "feature": "rps_tournament",
    "status": "in-progress",
    "summary": "Changes the standard game mode or match length for Rock Paper Scissors.",
    "description": "Changes the standard game mode or match length for Rock Paper Scissors.",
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
    "summary": "Starts the Rock Paper Scissors tournament once the sign-up is closed.",
    "description": "Starts the Rock Paper Scissors tournament once the sign-up is closed.",
    "usage": "!rpsstart",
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
    "area": "moderation",
    "feature": "security",
    "status": "in-progress",
    "summary": "Shows how the protection against raids and new accounts is set, with a button to change it.",
    "description": "Shows how the protection against raids and new accounts is set, with a button to change it.",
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
    "summary": "Sells things you mined for coins. For example: !sell diamond 5.",
    "description": "Sells things you mined for coins. For example: !sell diamond 5.",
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
    "summary": "Sells everything you mined for coins. Your gear stays.",
    "description": "Sells everything you mined for coins. Your gear stays.",
    "usage": "!sellall",
    "aliases": [],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "server-management",
    "area": "admin",
    "feature": "server_management",
    "status": "finished",
    "summary": "Opens the menu for running the server.",
    "description": "Opens the menu for running the server.",
    "usage": "/server-management",
    "aliases": [],
    "permissions": "Administrators",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "serverinfo",
    "area": "utility",
    "feature": "utility",
    "status": "finished",
    "summary": "Shows information about the server, just like !info server.",
    "description": "Shows information about the server, just like !info server.",
    "usage": "!serverinfo",
    "aliases": [],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "servermanagement",
    "area": "admin",
    "feature": "server_management",
    "status": "finished",
    "summary": "Opens the menu for running the server.",
    "description": "Opens the menu for running the server.",
    "usage": "!servermanagement",
    "aliases": [
      "servermenu",
      "guildmenu"
    ],
    "permissions": "Administrators",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "serverstats",
    "area": "admin",
    "feature": "admin",
    "status": "in-progress",
    "summary": "Shows how many members, channels and roles the server has.",
    "description": "Shows how many members, channels and roles the server has.",
    "usage": "!serverstats",
    "aliases": [],
    "permissions": "Administrators",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "set",
    "area": "management",
    "feature": "channel",
    "status": "in-progress",
    "summary": "Sets whether a role can see a channel or category.",
    "description": "Sets whether a role can see a channel or category.",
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
    "area": "economy",
    "feature": "economy",
    "status": "in-progress",
    "summary": "Picks the channel where coin changes are written down.",
    "description": "Picks the channel where coin changes are written down.",
    "usage": "!setlogchannel #channel",
    "aliases": [],
    "permissions": "Administrators",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "setrole",
    "area": "management",
    "feature": "role",
    "status": "in-progress",
    "summary": "Gives a role to members after a number of days in the server.",
    "description": "Gives a role to members after a number of days in the server.",
    "usage": "!setrole",
    "aliases": [],
    "permissions": "Administrators",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "settings",
    "area": "admin",
    "feature": "settings",
    "status": "in-progress",
    "summary": "Opens all settings of the bot.",
    "description": "Opens all settings of the bot.",
    "usage": "!settings",
    "aliases": [],
    "permissions": "Administrators",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "settings access",
    "area": "admin",
    "feature": "settings",
    "status": "in-progress",
    "summary": "Shows who can use which part of the bot, and where. It changes nothing.",
    "description": "Shows who can use which part of the bot, and where. It changes nothing.",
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
    "summary": "Tell what your server is about. The AI suggests a setup, and you decide what to use.",
    "description": "Tell what your server is about. The AI suggests a setup, and you decide what to use.",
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
    "summary": "Tell what your server is about. The bot suggests a setup, and you decide what to use.",
    "description": "Tell what your server is about. The bot suggests a setup, and you decide what to use.",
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
    "area": "economy",
    "feature": "economy",
    "status": "in-progress",
    "summary": "Opens the shop, where you spend your coins.",
    "description": "Opens the shop, where you spend your coins.",
    "usage": "!shop",
    "aliases": [],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "signup",
    "area": "community",
    "feature": "event_signup",
    "status": "finished",
    "summary": "Shows the open sign-ups, or posts a new one.",
    "description": "Shows the open sign-ups, or posts a new one.",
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
    "area": "community",
    "feature": "event_signup",
    "status": "finished",
    "summary": "Posts a sign-up for a Bloons TD 6 Social Season, with the result your team can expect.",
    "description": "Posts a sign-up for a Bloons TD 6 Social Season, with the result your team can expect.",
    "usage": "/signup bloons",
    "aliases": [],
    "permissions": "Members with Manage Channels",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "signup close",
    "area": "community",
    "feature": "event_signup",
    "status": "finished",
    "summary": "Closes a sign-up now.",
    "description": "Closes a sign-up now.",
    "usage": "!signup close <number>",
    "aliases": [],
    "permissions": "Members with Manage Channels",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "signup event",
    "area": "community",
    "feature": "event_signup",
    "status": "finished",
    "summary": "Posts a sign-up for any event, with your own answers.",
    "description": "Posts a sign-up for any event, with your own answers.",
    "usage": "/signup event",
    "aliases": [],
    "permissions": "Members with Manage Channels",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "signup list",
    "area": "community",
    "feature": "event_signup",
    "status": "finished",
    "summary": "Shows the open sign-ups in this server.",
    "description": "Shows the open sign-ups in this server.",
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
    "summary": "Spends a skill point on one skill. For example: !skill mining.",
    "description": "Spends a skill point on one skill. For example: !skill mining.",
    "usage": "!skill",
    "aliases": [],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [
      "!skill mining"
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
    "usage": "!skills",
    "aliases": [],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "slowmode",
    "area": "management",
    "feature": "channel",
    "status": "in-progress",
    "summary": "Sets how long members must wait between messages in a channel.",
    "description": "Sets how long members must wait between messages in a channel.",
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
    "name": "spotlight",
    "area": "community",
    "feature": "community_spotlight",
    "status": "finished",
    "summary": "Shows who is active, who levelled up and who plays the most.",
    "description": "Shows who is active, who levelled up and who plays the most.",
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
    "name": "stash",
    "area": "games",
    "feature": "mining",
    "status": "in-progress",
    "summary": "Puts something away in your vault. For example: !stash diamond 5.",
    "description": "Puts something away in your vault. For example: !stash diamond 5.",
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
    "area": "utility",
    "feature": "swearjar",
    "status": "finished",
    "summary": "Shows how often members have sworn. Add a member to see their count.",
    "description": "Shows how often members have sworn. Add a member to see their count.",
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
    "area": "utility",
    "feature": "swearjar",
    "status": "finished",
    "summary": "Sets the swear jar back to zero, for everyone or for one member.",
    "description": "Sets the swear jar back to zero, for everyone or for one member.",
    "usage": "!swearjar reset [@member]",
    "aliases": [],
    "permissions": "Members with Manage Server",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "swearjar show",
    "area": "utility",
    "feature": "swearjar",
    "status": "finished",
    "summary": "Shows how often members have sworn.",
    "description": "Shows how often members have sworn.",
    "usage": "/swearjar show",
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
    "usage": "!temproles (yours) or !temproles @member (staff)",
    "aliases": [],
    "permissions": "Staff",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "thanks",
    "area": "progression",
    "feature": "karma",
    "status": "in-progress",
    "summary": "Thanks a helpful member with a karma point.",
    "description": "Thanks a helpful member with a karma point.",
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
    "area": "community",
    "feature": "ticket",
    "status": "finished",
    "summary": "Opens a private talk with staff, or shows your open tickets.",
    "description": "Opens a private talk with staff, or shows your open tickets.",
    "usage": "!ticket",
    "aliases": [],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "ticket add",
    "area": "community",
    "feature": "ticket",
    "status": "finished",
    "summary": "Lets another member into this ticket.",
    "description": "Lets another member into this ticket.",
    "usage": "!ticket add",
    "aliases": [],
    "permissions": "Staff",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "ticket claim",
    "area": "community",
    "feature": "ticket",
    "status": "finished",
    "summary": "Shows that you are handling this ticket.",
    "description": "Shows that you are handling this ticket.",
    "usage": "!ticket claim",
    "aliases": [],
    "permissions": "Staff",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "ticket close",
    "area": "community",
    "feature": "ticket",
    "status": "finished",
    "summary": "Closes this ticket. Staff and the member who opened it can do this.",
    "description": "Closes this ticket. Staff and the member who opened it can do this.",
    "usage": "!ticket close",
    "aliases": [],
    "permissions": "Staff",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "ticket new",
    "area": "community",
    "feature": "ticket",
    "status": "finished",
    "summary": "Opens a ticket straight away, about the subject you type.",
    "description": "Opens a ticket straight away, about the subject you type.",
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
    "area": "community",
    "feature": "ticket",
    "status": "finished",
    "summary": "Takes a member out of this ticket.",
    "description": "Takes a member out of this ticket.",
    "usage": "!ticket remove",
    "aliases": [],
    "permissions": "Staff",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "ticketblacklist",
    "area": "community",
    "feature": "ticket",
    "status": "finished",
    "summary": "Decides who may not open tickets.",
    "description": "Decides who may not open tickets.",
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
    "area": "community",
    "feature": "ticket",
    "status": "finished",
    "summary": "Stops a member from opening tickets.",
    "description": "Stops a member from opening tickets.",
    "usage": "!ticketblacklist add",
    "aliases": [],
    "permissions": "Members with Manage Server",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "ticketblacklist remove",
    "area": "community",
    "feature": "ticket",
    "status": "finished",
    "summary": "Lets a member open tickets again.",
    "description": "Lets a member open tickets again.",
    "usage": "!ticketblacklist remove",
    "aliases": [],
    "permissions": "Members with Manage Server",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "ticketlimit",
    "area": "community",
    "feature": "ticket",
    "status": "finished",
    "summary": "Sets how many tickets a member can have open at once, from 1 to 25.",
    "description": "Sets how many tickets a member can have open at once, from 1 to 25.",
    "usage": "!ticketlimit",
    "aliases": [],
    "permissions": "Members with Manage Server",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "ticketpanel",
    "area": "community",
    "feature": "ticket",
    "status": "finished",
    "summary": "Posts the message with the button that opens a ticket.",
    "description": "Posts the message with the button that opens a ticket.",
    "usage": "!ticketpanel",
    "aliases": [],
    "permissions": "Members with Manage Server",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "ticketsetup",
    "area": "community",
    "feature": "ticket",
    "status": "finished",
    "summary": "Opens the settings for tickets.",
    "description": "Opens the settings for tickets.",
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
    "area": "moderation",
    "feature": "proof_channel",
    "status": "finished",
    "summary": "Lets a winner into #proof for a number of minutes. After that it closes by itself.",
    "description": "Lets a winner into #proof for a number of minutes. After that it closes by itself.",
    "usage": "!timedprize @winner <minutes>",
    "aliases": [],
    "permissions": "Members with Manage Channels",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "timeout",
    "area": "moderation",
    "feature": "moderation",
    "status": "in-progress",
    "summary": "Stops a member from writing or talking for a number of minutes.",
    "description": "Stops a member from writing or talking for a number of minutes.",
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
    "area": "management",
    "feature": "channel",
    "status": "in-progress",
    "summary": "Sets the text at the top of a channel. Leave the text out to remove it.",
    "description": "Sets the text at the top of a channel. Leave the text out to remove it.",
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
    "area": "economy",
    "feature": "treasury",
    "status": "finished",
    "summary": "Shows how many coins the server has together. You can add some of yours.",
    "description": "Shows how many coins the server has together. You can add some of yours.",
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
    "area": "economy",
    "feature": "treasury",
    "status": "finished",
    "summary": "Gives some of your coins to the server.",
    "description": "Gives some of your coins to the server.",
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
    "area": "economy",
    "feature": "treasury",
    "status": "finished",
    "summary": "Gives coins from the server's pot to a member.",
    "description": "Gives coins from the server's pot to a member.",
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
    "area": "utility",
    "feature": "general",
    "status": "finished",
    "summary": "Asks a trivia question, with a button that shows the answer.",
    "description": "Asks a trivia question, with a button that shows the answer.",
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
    "area": "moderation",
    "feature": "moderation",
    "status": "in-progress",
    "summary": "Lets a banned person join again. You need their Discord user ID.",
    "description": "Lets a banned person join again. You need their Discord user ID.",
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
    "usage": "!unequip",
    "aliases": [],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "unlock",
    "area": "management",
    "feature": "channel",
    "status": "in-progress",
    "summary": "Opens a locked channel, so members can write again.",
    "description": "Opens a locked channel, so members can write again.",
    "usage": "!unlock <name|id>",
    "aliases": [],
    "permissions": "Administrators",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "unsetrole",
    "area": "management",
    "feature": "role",
    "status": "in-progress",
    "summary": "Stops giving a role after a number of days.",
    "description": "Stops giving a role after a number of days.",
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
    "usage": "!use",
    "aliases": [],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "userinfo",
    "area": "utility",
    "feature": "utility",
    "status": "finished",
    "summary": "Shows information about you or another member.",
    "description": "Shows information about you or another member.",
    "usage": "!userinfo",
    "aliases": [],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "utility",
    "area": "utility",
    "feature": "utility",
    "status": "finished",
    "summary": "Opens the menu with server info, polls and reminders.",
    "description": "Opens the menu with server info, polls and reminders.",
    "usage": "/utility",
    "aliases": [],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "utilitymenu",
    "area": "utility",
    "feature": "utility",
    "status": "finished",
    "summary": "Opens the menu with server info, polls and reminders.",
    "description": "Opens the menu with server info, polls and reminders.",
    "usage": "!utilitymenu",
    "aliases": [],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "uwulock",
    "area": "utility",
    "feature": "uwulock",
    "status": "finished",
    "summary": "Try a funny way of talking, or see who has to talk like that now.",
    "description": "Try a funny way of talking, or see who has to talk like that now.",
    "usage": "!uwulock",
    "aliases": [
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
    "name": "uwulock add",
    "area": "utility",
    "feature": "uwulock",
    "status": "finished",
    "summary": "Makes a member talk in a funny way for a while.",
    "description": "Makes a member talk in a funny way for a while.",
    "usage": "!uwulock add @member 10 pirate",
    "aliases": [],
    "permissions": "Members with Manage Messages",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "uwulock list",
    "area": "utility",
    "feature": "uwulock",
    "status": "finished",
    "summary": "Shows who has to talk in a funny way now.",
    "description": "Shows who has to talk in a funny way now.",
    "usage": "/uwulock list",
    "aliases": [],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "uwulock remove",
    "area": "utility",
    "feature": "uwulock",
    "status": "finished",
    "summary": "Lets a member talk normally again.",
    "description": "Lets a member talk normally again.",
    "usage": "!uwulock remove @member",
    "aliases": [],
    "permissions": "Members with Manage Messages",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "uwulock server",
    "area": "utility",
    "feature": "uwulock",
    "status": "finished",
    "summary": "Makes the whole server talk in a funny way for a while.",
    "description": "Makes the whole server talk in a funny way for a while.",
    "usage": "!uwulock server 10 pirate",
    "aliases": [],
    "permissions": "Members with Manage Server",
    "cooldown": null,
    "examples": [
      "!uwulock server 10 pirate"
    ],
    "planned": []
  },
  {
    "name": "uwulock server start",
    "area": "utility",
    "feature": "uwulock",
    "status": "finished",
    "summary": "Makes the whole server talk in a funny way.",
    "description": "Makes the whole server talk in a funny way.",
    "usage": "/uwulock server start",
    "aliases": [],
    "permissions": "Members with Manage Server",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "uwulock server stop",
    "area": "utility",
    "feature": "uwulock",
    "status": "finished",
    "summary": "Lets the whole server talk normally again.",
    "description": "Lets the whole server talk normally again.",
    "usage": "!uwulock server stop",
    "aliases": [],
    "permissions": "Members with Manage Server",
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
    "usage": "!vaultupgrade",
    "aliases": [],
    "permissions": "anyone",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "warn",
    "area": "moderation",
    "feature": "moderation",
    "status": "in-progress",
    "summary": "Gives a member a warning. After a number of warnings, a timeout follows by itself, or what you have set.",
    "description": "Gives a member a warning. After a number of warnings, a timeout follows by itself, or what you have set.",
    "usage": "!warn",
    "aliases": [],
    "permissions": "Moderators",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "welcome",
    "area": "community",
    "feature": "welcome",
    "status": "in-progress",
    "summary": "Shows how the greetings are set.",
    "description": "Shows how the greetings are set.",
    "usage": "!welcome",
    "aliases": [],
    "permissions": "Members with Manage Server",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "word",
    "area": "moderation",
    "feature": "cleanup",
    "status": "finished",
    "summary": "Shows the blocked words.",
    "description": "Shows the blocked words.",
    "usage": "!word",
    "aliases": [],
    "permissions": "Administrators",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "word add",
    "area": "moderation",
    "feature": "cleanup",
    "status": "finished",
    "summary": "Blocks a word. End it with * to block longer forms too.",
    "description": "Blocks a word. End it with * to block longer forms too.",
    "usage": "!word add",
    "aliases": [],
    "permissions": "Administrators",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "word list",
    "area": "moderation",
    "feature": "cleanup",
    "status": "finished",
    "summary": "Shows all blocked words.",
    "description": "Shows all blocked words.",
    "usage": "!word list",
    "aliases": [],
    "permissions": "Administrators",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "word remove",
    "area": "moderation",
    "feature": "cleanup",
    "status": "finished",
    "summary": "Allows a blocked word again.",
    "description": "Allows a blocked word again.",
    "usage": "!word remove",
    "aliases": [],
    "permissions": "Administrators",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "wordmenu",
    "area": "moderation",
    "feature": "cleanup",
    "status": "finished",
    "summary": "Opens the menu for blocked words.",
    "description": "Opens the menu for blocked words.",
    "usage": "!wordmenu",
    "aliases": [],
    "permissions": "Administrators",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "work",
    "area": "economy",
    "feature": "economy",
    "status": "in-progress",
    "summary": "Pick a job and earn coins and XP. You can work once an hour.",
    "description": "Pick a job and earn coins and XP. You can work once an hour.",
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
    "summary": "Opens the workshop, where you repair gear or make new gear.",
    "description": "Opens the workshop, where you repair gear or make new gear.",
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
    "summary": "Opens the world you can explore: mining and fishing.",
    "description": "Opens the world you can explore: mining and fishing.",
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
    "area": "progression",
    "feature": "xp",
    "status": "finished",
    "summary": "Opens the settings for XP.",
    "description": "Opens the settings for XP.",
    "usage": "!xpconfig",
    "aliases": [],
    "permissions": "Administrators",
    "cooldown": null,
    "examples": [],
    "planned": []
  },
  {
    "name": "xpimport",
    "area": "progression",
    "feature": "xp",
    "status": "finished",
    "summary": "Copies members' levels from another bot, by reading its level-up messages. Nobody loses levels.",
    "description": "Copies members' levels from another bot, by reading its level-up messages. Nobody loses levels.",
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
    "area": "progression",
    "feature": "xp",
    "status": "finished",
    "summary": "Shows your level and XP.",
    "description": "Shows your level and XP.",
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
    "name": "Deathmatch",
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
    "name": "Chicken Farm",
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
    "id": "chain",
    "name": "Word Chain",
    "icon": "gamepad",
    "color": "var(--pink)",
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
    "version": "2026.12.23",
    "date": "Dec 23, 2026",
    "build": "7d7454f",
    "title": "Many more Bloons answers",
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
    "build": "7d7454f",
    "title": "The bot knows what you reply to",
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
    "build": "7d7454f",
    "title": "More is ready from the start",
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
    "build": "7d7454f",
    "title": "Sign-ups for events",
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
    "build": "7d7454f",
    "title": "The AI remembers 10 messages",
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
    "build": "7d7454f",
    "title": "The AI can look at pictures and GIFs",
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
    "build": "7d7454f",
    "title": "One answer when a feature is off",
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
    "build": "7d7454f",
    "title": "Readable text in every picture",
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
    "build": "7d7454f",
    "title": "Turning a feature off in a channel now works",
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
    "build": "7d7454f",
    "title": "The AI everywhere, but only when mentioned",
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
    "build": "7d7454f",
    "title": "Old buttons tell you they expired",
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
    "build": "7d7454f",
    "title": "A rank picture you can read",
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
    "build": "7d7454f",
    "title": "Light speech styles show too",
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
    "build": "7d7454f",
    "title": "Setup names your new Staff role",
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
    "build": "7d7454f",
    "title": "A speech lock always shows",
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
    "build": "7d7454f",
    "title": "Back works on the self-roles page",
    "changes": [
      {
        "type": "fixed",
        "text": "Back works on the self-roles page"
      }
    ]
  },
  {
    "version": "2026.12.22",
    "date": "Dec 22, 2026",
    "build": "7d7454f",
    "title": "Start a giveaway from !giveaway",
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
    "build": "7d7454f",
    "title": "One switch for the AI, and an answer for the owner",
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
    "build": "7d7454f",
    "title": "Speech styles that sound like someone",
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
    "build": "7d7454f",
    "title": "Find anything in your own words",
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
    "build": "7d7454f",
    "title": "See which setting counts where you are",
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
    "build": "7d7454f",
    "title": "Setup without dead ends",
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
    "build": "7d7454f",
    "title": "New public bot website",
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
    "build": "7d7454f",
    "title": "Owner review inbox on the dashboard",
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
    "build": "7d7454f",
    "title": "Command-alias suggestions",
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
      "name": "Games",
      "area": "games",
      "desc": "Quick, replayable fun that keeps members coming back.",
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
      "name": "Moderation",
      "area": "moderation",
      "desc": "Keep your community healthy without the busywork.",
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
      "name": "Economy",
      "area": "economy",
      "desc": "Currency, inventory and mining to keep members engaged.",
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
      "name": "Admin",
      "area": "admin",
      "desc": "Settings, logs and control for server owners.",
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
      "name": "Community",
      "area": "community",
      "desc": "Welcome, spotlight and celebrate your members.",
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
      "name": "Progression",
      "area": "progression",
      "desc": "Turn activity into status with XP and ranks.",
      "state": "operational",
      "uptime": "99.9%",
      "latency": "70ms",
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
      "name": "Utility",
      "area": "utility",
      "desc": "The little tools a busy server needs every day.",
      "state": "operational",
      "uptime": "99.9%",
      "latency": "77ms",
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
      "name": "Management",
      "area": "management",
      "desc": "Channels and roles, managed from chat.",
      "state": "operational",
      "uptime": "99.9%",
      "latency": "84ms",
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
      "latency": "91ms",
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
    "name": "AI Platform",
    "emoji": "🤖",
    "area": "admin",
    "description": "Optional AI answers: choose where the bot may answer, and check that it works.",
    "tags": [
      "ai",
      "platform",
      "diagnostics",
      "providers"
    ],
    "is_game": false
  },
  {
    "key": "admin",
    "name": "Administration",
    "emoji": "⚙️",
    "area": "admin",
    "description": "Bot modules, server stats, diagnostics",
    "tags": [
      "admin",
      "cogs",
      "management",
      "diagnostics"
    ],
    "is_game": false
  },
  {
    "key": "diagnostic",
    "name": "Diagnostics",
    "emoji": "🩺",
    "area": "admin",
    "description": "Bot health, latency, and system diagnostics",
    "tags": [
      "diagnostics",
      "health",
      "latency",
      "debug"
    ],
    "is_game": false
  },
  {
    "key": "logging",
    "name": "Server Logging",
    "emoji": "📝",
    "area": "admin",
    "description": "Writes down what happens in the server, in a channel for staff.",
    "tags": [
      "logging",
      "audit",
      "moderation",
      "cleanup"
    ],
    "is_game": false
  },
  {
    "key": "server_management",
    "name": "Server Management",
    "emoji": "🧭",
    "area": "admin",
    "description": "One menu for moderation, channels, roles, cleaning up and setup.",
    "tags": [
      "admin",
      "hub",
      "navigation",
      "operations"
    ],
    "is_game": false
  },
  {
    "key": "settings",
    "name": "Settings",
    "emoji": "⚙️",
    "area": "admin",
    "description": "Change every setting of the bot, and see who changed what.",
    "tags": [
      "settings",
      "configuration",
      "audit",
      "platform"
    ],
    "is_game": false
  },
  {
    "key": "ux_lab",
    "name": "UX Lab",
    "emoji": "🧪",
    "area": "admin",
    "description": "Interface gallery — browse UI patterns, all fake & safe",
    "tags": [
      "admin",
      "design",
      "gallery",
      "patterns"
    ],
    "is_game": false
  },
  {
    "key": "community",
    "name": "Community",
    "emoji": "🌱",
    "area": "community",
    "description": "One menu for levels, roles, the starboard and other member activities.",
    "tags": [
      "community",
      "hub",
      "progression"
    ],
    "is_game": false
  },
  {
    "key": "community_spotlight",
    "name": "Community Spotlight",
    "emoji": "🌟",
    "area": "community",
    "description": "Shows who is active, who levelled up and who plays the most.",
    "tags": [
      "spotlight",
      "activity",
      "leaderboard",
      "community"
    ],
    "is_game": false
  },
  {
    "key": "event_signup",
    "name": "Event sign-ups",
    "emoji": "📋",
    "area": "community",
    "description": "Ask who joins an event. Everyone sees the count for each answer.",
    "tags": [
      "event",
      "signup",
      "rsvp",
      "attendance",
      "bloons"
    ],
    "is_game": false
  },
  {
    "key": "counters",
    "name": "Server Counters",
    "emoji": "📊",
    "area": "community",
    "description": "Shows how many members, people and bots you have, in the channel list.",
    "tags": [
      "counters",
      "stats",
      "members",
      "community"
    ],
    "is_game": false
  },
  {
    "key": "ticket",
    "name": "Support Tickets",
    "emoji": "🎫",
    "area": "community",
    "description": "Members open a private channel with your staff, with a button.",
    "tags": [
      "tickets",
      "support",
      "help",
      "staff"
    ],
    "is_game": false
  },
  {
    "key": "welcome",
    "name": "Welcome",
    "emoji": "👋",
    "area": "community",
    "description": "Greets new members, says goodbye, and can give a first role.",
    "tags": [
      "welcome",
      "greeting",
      "onboarding",
      "community"
    ],
    "is_game": false
  },
  {
    "key": "economy",
    "name": "Economy",
    "emoji": "💰",
    "area": "economy",
    "description": "Members earn coins every day or by working, and spend them in the shop.",
    "tags": [
      "economy",
      "currency",
      "coins",
      "progression"
    ],
    "is_game": false
  },
  {
    "key": "inventory",
    "name": "Inventory",
    "emoji": "🎒",
    "area": "economy",
    "description": "Everything you own in one place. Combine items into new ones.",
    "tags": [
      "inventory",
      "items",
      "crafting"
    ],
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
    "is_game": true
  },
  {
    "key": "treasury",
    "name": "Treasury",
    "emoji": "🏛️",
    "area": "economy",
    "description": "A shared pot of coins for the server. Everyone gives, managers hand out.",
    "tags": [
      "treasury",
      "economy",
      "coins",
      "governance"
    ],
    "is_game": false
  },
  {
    "key": "btd6",
    "name": "Bloons TD 6",
    "emoji": "🐵",
    "area": "utility",
    "description": "Ask about towers, heroes, rounds, paragons and live events, or look at your own stats.",
    "tags": [
      "games",
      "btd6",
      "bloons",
      "tower defense"
    ],
    "is_game": false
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
    "is_game": true
  },
  {
    "key": "farm",
    "name": "Chicken Farm",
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
    "is_game": true
  },
  {
    "key": "deathmatch",
    "name": "Deathmatch",
    "emoji": "⚔️",
    "area": "games",
    "description": "Challenge a member and take turns until one of you is out.",
    "tags": [
      "games",
      "duel",
      "pvp",
      "deathmatch"
    ],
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
    "is_game": true
  },
  {
    "key": "games",
    "name": "Games",
    "emoji": "🎮",
    "area": "games",
    "description": "Competitive games and channel activities",
    "tags": [
      "games",
      "hub",
      "activities"
    ],
    "is_game": false
  },
  {
    "key": "project_moon",
    "name": "Limbus Company",
    "emoji": "🌑",
    "area": "utility",
    "description": "Look up Sinners, Sins, status effects, damage types and E.G.O grades.",
    "tags": [
      "games",
      "project moon",
      "limbus",
      "reference"
    ],
    "is_game": false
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
    "is_game": true
  },
  {
    "key": "chain",
    "name": "Word Chain",
    "emoji": "🔗",
    "area": "games",
    "description": "A channel where only one word is allowed. Keep the chain going.",
    "tags": [
      "games",
      "words",
      "chain"
    ],
    "is_game": true
  },
  {
    "key": "channel",
    "name": "Channels",
    "emoji": "📐",
    "area": "management",
    "description": "Make, copy, lock and delete channels and categories.",
    "tags": [
      "channels",
      "management",
      "permissions"
    ],
    "is_game": false
  },
  {
    "key": "role",
    "name": "Roles",
    "emoji": "🎭",
    "area": "management",
    "description": "Gives roles automatically, by level or by time in the server.",
    "tags": [
      "roles",
      "assignment",
      "automation"
    ],
    "is_game": false
  },
  {
    "key": "automod",
    "name": "Automod",
    "emoji": "🛡️",
    "area": "moderation",
    "description": "Removes spam, invite links, shouting in capitals and mass pings.",
    "tags": [
      "automod",
      "moderation",
      "safety",
      "spam",
      "filter"
    ],
    "is_game": false
  },
  {
    "key": "cleanup",
    "name": "Cleanup",
    "emoji": "🧹",
    "area": "moderation",
    "description": "Blocks words you choose and tidies up old commands and messages.",
    "tags": [
      "cleanup",
      "words",
      "moderation",
      "hygiene"
    ],
    "is_game": false
  },
  {
    "key": "proof_channel",
    "name": "Giveaways & Prizes",
    "emoji": "📋",
    "area": "moderation",
    "description": "Run giveaways, collect proof and give winners a private channel.",
    "tags": [
      "proof",
      "events",
      "access",
      "giveaway"
    ],
    "is_game": false
  },
  {
    "key": "image_moderation",
    "name": "Image moderation",
    "emoji": "🖼️",
    "area": "moderation",
    "description": "Checks uploaded pictures for sexual, violent or hateful content.",
    "tags": [
      "image",
      "moderation",
      "safety",
      "nsfw",
      "filter"
    ],
    "is_game": false
  },
  {
    "key": "moderation",
    "name": "Moderation",
    "emoji": "🔨",
    "area": "moderation",
    "description": "Warnings, timeouts, kicks and bans, with a record for every member.",
    "tags": [
      "moderation",
      "safety",
      "logs",
      "warn",
      "ban"
    ],
    "is_game": false
  },
  {
    "key": "security",
    "name": "Server Security",
    "emoji": "🛡️",
    "area": "moderation",
    "description": "Notices raids and brand-new accounts when people join.",
    "tags": [
      "security",
      "raid",
      "moderation",
      "safety"
    ],
    "is_game": false
  },
  {
    "key": "karma",
    "name": "Karma",
    "emoji": "✨",
    "area": "progression",
    "description": "Thank somebody who helped you with !thanks. Everyone can see the total.",
    "tags": [
      "karma",
      "reputation",
      "thanks",
      "progression",
      "leaderboard"
    ],
    "is_game": false
  },
  {
    "key": "leaderboard",
    "name": "Leaderboard",
    "emoji": "🏆",
    "area": "progression",
    "description": "Who is on top in XP, coins and games.",
    "tags": [
      "leaderboard",
      "rankings",
      "stats"
    ],
    "is_game": false
  },
  {
    "key": "xp",
    "name": "XP & Levels",
    "emoji": "⭐",
    "area": "progression",
    "description": "Members earn XP by taking part, and go up in level.",
    "tags": [
      "xp",
      "levels",
      "progression",
      "leaderboard"
    ],
    "is_game": false
  },
  {
    "key": "four_twenty",
    "name": "420",
    "emoji": "🍃",
    "area": "utility",
    "description": "A small joke page with 420 wisdom and number facts.",
    "tags": [
      "fun",
      "easter-egg",
      "420"
    ],
    "is_game": false
  },
  {
    "key": "general",
    "name": "General",
    "emoji": "💬",
    "area": "utility",
    "description": "Small extras, such as trivia and information about the bot.",
    "tags": [
      "general",
      "info",
      "community"
    ],
    "is_game": false
  },
  {
    "key": "help",
    "name": "Help",
    "emoji": "📚",
    "area": "utility",
    "description": "Finds the right command when you say what you want to do.",
    "tags": [
      "help",
      "commands",
      "discovery"
    ],
    "is_game": false
  },
  {
    "key": "uwulock",
    "name": "Speech styles",
    "emoji": "🗣️",
    "area": "utility",
    "description": "Talk like a pirate, a gangster or in uwu (uwulock)",
    "tags": [
      "uwulock",
      "speech",
      "pirate",
      "gangster",
      "uwu",
      "fun",
      "lock"
    ],
    "is_game": false
  },
  {
    "key": "swearjar",
    "name": "Swear jar",
    "emoji": "🫙",
    "area": "utility",
    "description": "Counts how often members swear.",
    "tags": [
      "swearjar",
      "swear",
      "jar",
      "fun",
      "leaderboard"
    ],
    "is_game": false
  },
  {
    "key": "utility",
    "name": "Utility",
    "emoji": "🔧",
    "area": "utility",
    "description": "Polls, reminders and information about the server.",
    "tags": [
      "utility",
      "tools",
      "general"
    ],
    "is_game": false
  }
];

const BUILD = {
  "commit": "7d7454f",
  "subject": "Merge pull request #2538 from menno420/claude/site-games-tab",
  "committed_at": "2026-12-23T08:19:32Z"
};

const COUNTS = {
  "commands": 525,
  "features": 46,
  "games": 10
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
          "does": "Shows which filters are on: spam, invite links, capitals, mass pings.",
          "example": "!automod",
          "see": "A list of filters with their limits. You change them in !settings.",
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
          "see": "Robin gets a karma point.",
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
          "command": "uwulock add",
          "does": "Makes someone talk like a pirate, a gangster or in uwu for a while.",
          "example": "!uwulock add @Robin 10 pirate",
          "words": "speech funny voice pirate uwu gangster joke style"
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
  },
  "features": {
    "btd6": {
      "name": "Bloons TD 6",
      "area": "utility",
      "text": "Ask about towers, heroes, rounds, paragons and live events, or look at your own stats."
    },
    "project_moon": {
      "name": "Limbus Company",
      "area": "utility",
      "text": "Look up Sinners, Sins, status effects, damage types and E.G.O grades."
    },
    "mining": {
      "area": "games",
      "text": "Walk through a mine, dig for ore and use what you find."
    },
    "blackjack": {
      "text": "Beat the bot or another member to 21, for coins."
    },
    "casino": {
      "text": "A Texas Hold'em table in the channel, for several players.",
      "name": "Poker",
      "emoji": "♠️"
    },
    "farm": {
      "text": "Hens lay eggs while you are away. Sell them and buy more hens."
    },
    "counting": {
      "text": "Count up together in one channel, from simple counting to number puzzles."
    },
    "creature": {
      "text": "Go looking for creatures, catch them and fill your collection."
    },
    "deathmatch": {
      "text": "Challenge a member and take turns until one of you is out."
    },
    "fishing": {
      "text": "Cast a line, react when it bites, and collect every fish."
    },
    "rps_tournament": {
      "text": "Against the bot, a member, or the whole server in a tournament."
    },
    "chain": {
      "text": "A channel where only one word is allowed. Keep the chain going."
    },
    "ai": {
      "text": "Optional AI answers: choose where the bot may answer, and check that it works."
    },
    "logging": {
      "text": "Writes down what happens in the server, in a channel for staff."
    },
    "server_management": {
      "text": "One menu for moderation, channels, roles, cleaning up and setup."
    },
    "settings": {
      "name": "Settings",
      "text": "Change every setting of the bot, and see who changed what."
    },
    "automod": {
      "text": "Removes spam, invite links, shouting in capitals and mass pings."
    },
    "cleanup": {
      "text": "Blocks words you choose and tidies up old commands and messages."
    },
    "proof_channel": {
      "text": "Run giveaways, collect proof and give winners a private channel."
    },
    "image_moderation": {
      "text": "Checks uploaded pictures for sexual, violent or hateful content."
    },
    "moderation": {
      "text": "Warnings, timeouts, kicks and bans, with a record for every member."
    },
    "security": {
      "text": "Notices raids and brand-new accounts when people join."
    },
    "economy": {
      "text": "Members earn coins every day or by working, and spend them in the shop."
    },
    "inventory": {
      "text": "Everything you own in one place. Combine items into new ones."
    },
    "treasury": {
      "text": "A shared pot of coins for the server. Everyone gives, managers hand out."
    },
    "community": {
      "text": "One menu for levels, roles, the starboard and other member activities."
    },
    "community_spotlight": {
      "text": "Shows who is active, who levelled up and who plays the most."
    },
    "event_signup": {
      "text": "Ask who joins an event. Everyone sees the count for each answer."
    },
    "counters": {
      "text": "Shows how many members, people and bots you have, in the channel list."
    },
    "ticket": {
      "text": "Members open a private channel with your staff, with a button."
    },
    "welcome": {
      "text": "Greets new members, says goodbye, and can give a first role."
    },
    "karma": {
      "text": "Thank somebody who helped you with !thanks. Everyone can see the total."
    },
    "leaderboard": {
      "text": "Who is on top in XP, coins and games."
    },
    "xp": {
      "text": "Members earn XP by taking part, and go up in level."
    },
    "four_twenty": {
      "text": "A small joke page with 420 wisdom and number facts."
    },
    "general": {
      "text": "Small extras, such as trivia and information about the bot."
    },
    "help": {
      "text": "Finds the right command when you say what you want to do."
    },
    "swearjar": {
      "text": "Counts how often members swear."
    },
    "utility": {
      "text": "Polls, reminders and information about the server."
    },
    "channel": {
      "text": "Make, copy, lock and delete channels and categories."
    },
    "role": {
      "text": "Gives roles automatically, by level or by time in the server."
    }
  },
  "commands": {
    "+prize": "Lets a winner into the #proof channel to post proof.",
    "-prize": "Ends a winner's turn in #proof and puts the channel back as it was.",
    "420": "Opens the 420 page: wisdom and number facts.",
    "admin": "Opens everything for administrators.",
    "adminmenu": "Opens everything for administrators.",
    "ai": "Opens the menu for AI answers.",
    "ai forget": "Makes the AI forget the conversation in this channel.",
    "ai policy": "Shows whether the AI may answer in a channel, and which setting decides that.",
    "ai settings": "Opens the settings for AI answers.",
    "ai status": "Shows whether the AI is available and working.",
    "ai why-no-response": "Shows why the AI did not answer lately.",
    "ascend": "Climbs one level up in the mine.",
    "assignroles": "Gives everyone the roles they have earned by time in the server, right now.",
    "automod": "Shows how the spam filters are set, with a button to change them.",
    "avatar": "Shows someone's profile picture.",
    "bait": "Buy bait and put it on your hook. Bait attracts bigger fish.",
    "balance": "Shows how many coins you or another member has.",
    "ban": "Bans a member from the server.",
    "bjstart": "Starts a waiting Blackjack tournament now.",
    "bjstatus": "Shows how the Blackjack tournament is going.",
    "bjtournament": "Starts a Blackjack tournament. You can set the entry fee, the number of rounds and the minutes to join.",
    "blackjack": "Play Blackjack against the bot or another member, with or without a bet.",
    "boathouse": "Build a Boathouse, so your energy comes back faster. Costs coral and wood.",
    "botinfo": "Shows how many servers the bot is in, how long it has been on, its speed and its version.",
    "btd6": "Opens the Bloons TD 6 menu: towers, rounds, events and your stats.",
    "btd6 ask": "Answers a question about Bloons TD 6.",
    "btd6 ct": "Shows the current Contested Territory events and their relic tiles.",
    "btd6 ctteam": "Shows how this server's Contested Territory team is doing. Members with Manage Server can set the team.",
    "btd6 estimate": "Estimates whether a tower can beat a boss, or which towers work well against it.",
    "btd6 events": "Shows live Bloons events and their leaderboards.",
    "btd6 events event": "Shows one event, with the towers you may use.",
    "btd6 events leaderboard": "Shows the top players of a race or boss event. The newest one, unless you pick another.",
    "btd6 events live": "Shows recent events: races, bosses, Contested Territory or odysseys.",
    "btd6 hero": "Shows a hero: price, levels and abilities.",
    "btd6 income": "Shows how much money a round, or a range of rounds, gives.",
    "btd6 profile": "Shows your own Bloons stats. You enter your key in a private form.",
    "btd6 rbe": "Shows how many pops it takes to clear a round, or a range of rounds.",
    "btd6 relic": "Shows what a Contested Territory relic does and which tile it is on. Short names work too, like SMS.",
    "btd6 round": "Shows what a round sends, or compares a range of rounds.",
    "btd6 status": "Shows which Bloons data the bot has and how new it is.",
    "btd6 strat": "Strategies from members: look, send in or review.",
    "btd6 strat browse": "Shows the strategies members have shared.",
    "btd6 strat mine": "Lists the strategies you sent in.",
    "btd6 strat pending": "Lists strategies waiting for staff.",
    "btd6 strat strategies": "Lists the strategies in this server.",
    "btd6 strat strategy": "Shows one strategy in full.",
    "btd6 strat submit": "Send in your own strategy.",
    "btd6 tower": "Shows a tower: prices, upgrades and stats.",
    "build": "Makes something from the materials you have. Without a name, you see everything you can make.",
    "buildable": "Shows what you can make right now with what you have.",
    "buildlist": "Shows everything you can make, and what it costs.",
    "bulkcreate": "Makes several channels at once.",
    "bulkdelete": "Deletes several channels at once, by name or by a word in their name.",
    "buy": "Buys mining gear with coins. For example: !buy iron sword.",
    "casino": "Opens the card game menu, with poker.",
    "catch": "Go into the wild and try to catch a creature.",
    "cbattle": "Challenge a member to a creature battle. Levels are made equal, so your collection and the creature types decide.",
    "cbattletop": "Shows who has won the most creature battles here.",
    "cbrecord": "Shows how many creature battles you or someone else won and lost.",
    "chain": "Shows the commands for word chains and word limits.",
    "chain create": "Starts a word chain: only the word you choose may be posted in that channel.",
    "chain delete": "Stops the word chain in a channel.",
    "chain list": "Shows all word chains and word limits in the server.",
    "chain removelimit": "Removes the word limit from a channel.",
    "chain setlimit": "Sets how many words a message in a channel may have. Longer messages are deleted.",
    "chainmenu": "Opens the menu for word chains.",
    "channelinfo": "Shows the details of a channel.",
    "channelmenu": "Opens the menu for channels.",
    "character": "Shows your mining character: gear, place in the mine, stats and wealth.",
    "chop": "Chops wood. With an axe you get twice as much.",
    "cleanup": "Opens everything for cleaning up messages.",
    "cleanuphistory": "Deletes messages of one kind from this channel, such as spam, links, attachments, old commands or messages with a certain word.",
    "clear": "Deletes the latest messages in this channel, up to 100. Without a number, it deletes 5.",
    "clearwarnings": "Removes all warnings of a member.",
    "clone": "Copies a channel under a new name.",
    "community": "Opens the community menu: levels, roles and activities.",
    "cook": "Cooks a fish you caught, to get mining energy back. You need a campfire. For example: !cook 3 minnow.",
    "count_info": "Shows the current number and the settings of a counting game.",
    "count_refresh": "Restarts every counting game in the server, and gives the channels the right name.",
    "count_rules": "Explains the rules of the counting game.",
    "counterpreset": "Picks a ready-made style for the member count channels. Without a name, you see the styles.",
    "counters": "Shows the member count channels and how they are set.",
    "countingmenu": "Opens the menu for counting games.",
    "counttop": "Shows who has counted right most often.",
    "craftbait": "Makes bait from small fish you caught. For example: !craftbait worm.",
    "craftcharm": "Makes a lucky charm for fishing from fish you caught, instead of paying coins.",
    "craftcurio": "Makes a decoration from coral for your collection.",
    "craftpearl": "Makes the best bait, the Royal Feast, from pearls.",
    "craftrod": "Makes the next better fishing rod from fish you caught, instead of paying coins.",
    "create": "Makes a channel, and sets whether a role can see it.",
    "createrole": "Makes a new role. The menu in !roles can do this too.",
    "creatures": "Opens the creatures menu: catch, look at your collection, battle.",
    "curios": "Shows your coral decorations and how much coral you have.",
    "daily": "Collect your daily reward. Come back every day for better chances.",
    "del": "Deletes a channel.",
    "deleterole": "Deletes a role.",
    "descend": "Goes one level deeper into the mine. For deeper levels you need a better light.",
    "dex": "Shows every creature you have caught.",
    "dextop": "Shows who has caught the most creatures here.",
    "dm_challenge": "Challenge a member to a duel. Without a name, the menu opens, where you can also fight the bot.",
    "dm_help": "Explains how a Deathmatch duel works.",
    "dock": "Build a Dock, so fish bite faster. Costs coral and wood.",
    "economy": "Opens the coin menu: daily, work, shop and balance.",
    "economymenu": "Opens the coin menu.",
    "eightball": "Ask the Magic 8-Ball a question with yes or no as the answer.",
    "end_match": "Ends a counting game and deletes its channel.",
    "equip": "Puts on a tool, light or charm, so it starts helping you. For example: !equip iron pickaxe.",
    "evt": "Makes or deletes a channel for an event.",
    "explore": "Look around in the mine. You may find something, or something may happen to you.",
    "fact": "Tells a random fact.",
    "farm": "Opens your chicken farm: collect eggs, buy hens and make the coop bigger.",
    "fastmine": "Mines once straight away, without buttons.",
    "fish": "Cast your line, wait for a bite and reel it in before the fish gets away.",
    "fishery": "Build a Fishery, so you catch two fish at once more often. Costs coral and wood.",
    "fishing": "Opens the fishing menu: cast, improve your rod and see your collection.",
    "fishlog": "Shows every kind of fish you have caught.",
    "fishtop": "Shows who has caught the most fish here.",
    "forecast": "Shows today's fishing weather and what it does to your catch. It is the same for everyone.",
    "forge": "Opens the Forge. Build it to make better gear.",
    "games": "Opens the menu with all games.",
    "gear": "Shows the gear you wear, how worn it is and what it does for you.",
    "generalmenu": "Opens the menu with general commands.",
    "giveaway": "Shows the running giveaways and how to start one.",
    "giveaway cancel": "Stops a giveaway. Nobody wins.",
    "giveaway end": "Ends a giveaway now and draws the winners.",
    "giveaway list": "Shows the running giveaways.",
    "giveaway reroll": "Draws new winners for a giveaway.",
    "giveaway start": "Starts a giveaway in this channel.",
    "givexp": "Gives XP to a member.",
    "greet": "The bot says hello to you.",
    "help": "Shows what the bot can do. Add what you want, like: !help block a word.",
    "home": "Opens your Home. Build it to give your character card your own style.",
    "imagemod": "Shows how the picture check is set, with buttons to change or test it.",
    "info": "Shows information about the server or a member.",
    "inventory": "Shows everything you own.",
    "invite": "Makes an invite link that works once.",
    "joblist": "Shows all jobs, what you need for them and how good you are at each.",
    "joke": "Tells a random joke.",
    "karma": "Shows how much karma you or another member has.",
    "karma add": "Gives a member a karma point, just like !thanks.",
    "kick": "Removes a member from the server. They can come back with a new invite.",
    "leaderboard": "Shows who is on top. Pick XP, coins or a game.",
    "list": "Shows all categories and channels.",
    "listreactroles": "Shows all messages where members get a role by reacting.",
    "loadout": "Saves sets of gear, so you can change everything at once. For example: !loadout save fishing.",
    "lock": "Closes a channel: members can read, but not write.",
    "logging": "Opens the menu for the logs.",
    "logging create": "Makes a new log channel. You see it first and then confirm.",
    "logging routes": "Shows which kind of log goes to which channel, with buttons to change it.",
    "logging set": "Picks the channel for one kind of log.",
    "logging status": "Shows what is written down, and where.",
    "logging test": "Sends a test message to the log channel.",
    "market": "Shows what you can sell and which mining gear you can buy.",
    "membercount": "Shows how many people and bots are in the server.",
    "mine": "Opens the mine. Walk around and dig with buttons.",
    "mineinv": "Shows everything you own, just like !inventory.",
    "minemenu": "Opens the mining menu.",
    "minestats": "Shows how many items you have, how deep you have been and your level.",
    "mineworld": "Shows the number that decides what this server's mine looks like. Managers can enter a new number for a new mine.",
    "moderation": "Opens everything for moderators.",
    "modlogs": "Shows the last 10 warnings, timeouts, kicks and bans of a member.",
    "modmenu": "Opens the moderation menu.",
    "motivate": "Sends you some encouragement.",
    "move": "Moves a channel to another category.",
    "myprofile": "Shows your profile in this server: what you take part in and your preferences.",
    "paragon": "Calculates the degree of a Bloons paragon.",
    "pay": "Sends some of your coins to another member.",
    "permissions": "Sets whether a role may write in a channel.",
    "ping": "Shows how fast the bot reacts.",
    "pm": "Opens the Limbus Company menu.",
    "pm damage": "Explains a damage type: Slash, Pierce or Blunt. Without a name, you see them all.",
    "pm ego": "Explains an E.G.O grade, from ZAYIN to ALEPH. Without a name, you see them all.",
    "pm list": "Shows a whole list: Sinners, Sins, damage types, E.G.O grades or status effects.",
    "pm lookup": "Looks up any Limbus Company name or word.",
    "pm mechanic": "Explains a part of combat, such as Clash, Speed or Sanity. Without a name, you see them all.",
    "pm origins": "Shows which book each Sinner comes from.",
    "pm sin": "Explains one of the 7 Sins. Without a name, you see them all.",
    "pm sinner": "Shows one of the 12 Sinners. Without a name, you see them all.",
    "pm status": "Explains a status effect, such as Burn, Bleed or Sinking. Without a name, you see them all.",
    "poker": "Opens a Texas Hold'em table in this channel, for several players.",
    "poll": "Starts a poll with 2 to 10 answers. Members vote by reacting.",
    "prizemenu": "Opens the menu for prize channels.",
    "prizestatus": "Shows who can see and write in #proof right now.",
    "quickcraft": "Makes the last gear that broke again, and puts it on.",
    "quote": "Sends a random famous quote.",
    "rank": "Shows your place in XP and coins. Add a game or a member to see that instead.",
    "reactroles": "Gives members a role when they react to a message with an emoji.",
    "remind": "Reminds you of something after the number of minutes you choose.",
    "removereactrole": "Stops giving a role for an emoji on a message.",
    "rename": "Gives a channel a new name.",
    "repair": "Repairs worn gear for coins. For example: !repair pickaxe.",
    "reset_count": "Starts the counting game in a channel again from the beginning.",
    "reset_inventory": "Empties a member's inventory in this server.",
    "resetxp": "Sets a member's XP back to zero.",
    "rod": "Shows your fishing rod. You can buy a better one with coins.",
    "rodrecipes": "Shows which fish you need for each fishing rod, and how many you have.",
    "rolecreator": "Opens the role menu.",
    "roleinfo": "Shows the details of a role.",
    "rolemenu": "Makes a menu where members pick their own roles.",
    "roles": "Opens the menu for roles.",
    "rolesettings": "Opens the role menu.",
    "rps": "Play Rock Paper Scissors against the bot or a member, with or without a bet.",
    "rpsbot": "Play a whole Rock Paper Scissors match against the bot.",
    "rpshelp": "Explains the Rock Paper Scissors tournament.",
    "rpsmatchup": "Lets two players in the tournament play against each other.",
    "rpsregister": "Opens the sign-up for a Rock Paper Scissors tournament. Members join by reacting.",
    "rpssettings": "Changes the standard game mode or match length for Rock Paper Scissors.",
    "rpsstart": "Starts the Rock Paper Scissors tournament once the sign-up is closed.",
    "sail": "Sail to deep water for rare fish that are harder to catch. Use it again to go back.",
    "security": "Shows how the protection against raids and new accounts is set, with a button to change it.",
    "sell": "Sells things you mined for coins. For example: !sell diamond 5.",
    "sellall": "Sells everything you mined for coins. Your gear stays.",
    "server-management": "Opens the menu for running the server.",
    "serverinfo": "Shows information about the server, just like !info server.",
    "servermanagement": "Opens the menu for running the server.",
    "serverstats": "Shows how many members, channels and roles the server has.",
    "set": "Sets whether a role can see a channel or category.",
    "set_skip_numbers": "Sets the step in a counting game that skips numbers. With 5 you count 5, 10, 15. The count starts again.",
    "setlogchannel": "Picks the channel where coin changes are written down.",
    "setrole": "Gives a role to members after a number of days in the server.",
    "settings": "Opens all settings of the bot.",
    "settings access": "Shows who can use which part of the bot, and where. It changes nothing.",
    "setup": "Sets the bot up in a few simple steps. Every step is saved straight away.",
    "setup-advanced": "Opens the long setup, with every part of the bot.",
    "setup-delegate": "Lets another member do the setup. Only the server owner can use this.",
    "setup-depth": "Picks how long the setup is: quick, standard or everything.",
    "setup-describe": "Tell what your server is about. The AI suggests a setup, and you decide what to use.",
    "setup-hub": "Opens the older setup menu.",
    "setup-reset": "Clears the setup choices you have not applied yet.",
    "setup-skip": "Skips a part of the setup.",
    "setup-status": "Shows how far the setup is.",
    "setup-undelegate": "Takes back someone's right to do the setup. Only the server owner can use this.",
    "setup-unskip": "Brings back a part of the setup you skipped.",
    "setupadvanced": "Opens the long setup, or goes on where you stopped.",
    "setupdescribe": "Tell what your server is about. The bot suggests a setup, and you decide what to use.",
    "setupstatus": "Shows how far the setup is.",
    "shop": "Opens the shop, where you spend your coins.",
    "signup": "Shows the open sign-ups, or posts a new one.",
    "signup bloons": "Posts a sign-up for a Bloons TD 6 Social Season, with the result your team can expect.",
    "signup close": "Closes a sign-up now.",
    "signup event": "Posts a sign-up for any event, with your own answers.",
    "signup list": "Shows the open sign-ups in this server.",
    "skill": "Spends a skill point on one skill. For example: !skill mining.",
    "skills": "Opens your skills. Spend points on what you want to get better at.",
    "slowmode": "Sets how long members must wait between messages in a channel.",
    "spotlight": "Shows who is active, who levelled up and who plays the most.",
    "starboard": "Shows or picks the channel for the best messages, and how many stars a message needs.",
    "starboard ignore": "Keeps messages from a channel off the starboard.",
    "starboard off": "Switches the starboard off. Your settings are kept.",
    "starboard panel": "Opens the settings for the starboard.",
    "starboard selfstar": "Sets whether a star on your own message counts. Type on or off after it.",
    "starboard unignore": "Lets messages from a channel onto the starboard again.",
    "start_match": "Starts a counting game in a new channel. Pick how to count, such as normal, reverse, skip or prime.",
    "stash": "Puts something away in your vault. For example: !stash diamond 5.",
    "swearjar": "Shows how often members have sworn. Add a member to see their count.",
    "swearjar reset": "Sets the swear jar back to zero, for everyone or for one member.",
    "swearjar show": "Shows how often members have sworn.",
    "temprole": "Gives a member a role for a limited time.",
    "temproles": "Shows which temporary roles you have. Staff can look at other members too.",
    "thanks": "Thanks a helpful member with a karma point.",
    "ticket": "Opens a private talk with staff, or shows your open tickets.",
    "ticket add": "Lets another member into this ticket.",
    "ticket claim": "Shows that you are handling this ticket.",
    "ticket close": "Closes this ticket. Staff and the member who opened it can do this.",
    "ticket new": "Opens a ticket straight away, about the subject you type.",
    "ticket remove": "Takes a member out of this ticket.",
    "ticketblacklist": "Decides who may not open tickets.",
    "ticketblacklist add": "Stops a member from opening tickets.",
    "ticketblacklist remove": "Lets a member open tickets again.",
    "ticketlimit": "Sets how many tickets a member can have open at once, from 1 to 25.",
    "ticketpanel": "Posts the message with the button that opens a ticket.",
    "ticketsetup": "Opens the settings for tickets.",
    "tidepool": "Build a Tide Pool, so you catch rare fish more often. Costs coral.",
    "timedprize": "Lets a winner into #proof for a number of minutes. After that it closes by itself.",
    "timeout": "Stops a member from writing or talking for a number of minutes.",
    "titles": "Shows the titles you have earned. Pick one for your character card.",
    "toggle_reset_on_wrong_count": "Switches on or off that a wrong number starts the count again.",
    "toggle_turns": "Switches on or off that members must take turns when counting.",
    "topic": "Sets the text at the top of a channel. Leave the text out to remove it.",
    "treasury": "Shows how many coins the server has together. You can add some of yours.",
    "treasury contribute": "Gives some of your coins to the server.",
    "treasury grant": "Gives coins from the server's pot to a member.",
    "trivia": "Asks a trivia question, with a button that shows the answer.",
    "trophies": "Shows the heaviest fish caught in this server.",
    "unban": "Lets a banned person join again. You need their Discord user ID.",
    "unequip": "Takes off a piece of gear.",
    "unlock": "Opens a locked channel, so members can write again.",
    "unsetrole": "Stops giving a role after a number of days.",
    "unstash": "Takes something out of your vault. For example: !unstash diamond 5.",
    "use": "Uses a special item, such as a torch or dynamite. For example: !use torch.",
    "userinfo": "Shows information about you or another member.",
    "utility": "Opens the menu with server info, polls and reminders.",
    "utilitymenu": "Opens the menu with server info, polls and reminders.",
    "uwulock": "Try a funny way of talking, or see who has to talk like that now.",
    "uwulock add": "Makes a member talk in a funny way for a while.",
    "uwulock list": "Shows who has to talk in a funny way now.",
    "uwulock remove": "Lets a member talk normally again.",
    "uwulock server": "Makes the whole server talk in a funny way for a while.",
    "uwulock server start": "Makes the whole server talk in a funny way.",
    "uwulock server stop": "Lets the whole server talk normally again.",
    "vault": "Opens your vault, where you keep things apart from what you carry.",
    "vaultupgrade": "Makes your vault bigger, for coins.",
    "warn": "Gives a member a warning. After a number of warnings, a timeout follows by itself, or what you have set.",
    "welcome": "Shows how the greetings are set.",
    "word": "Shows the blocked words.",
    "word add": "Blocks a word. End it with * to block longer forms too.",
    "word list": "Shows all blocked words.",
    "word remove": "Allows a blocked word again.",
    "wordmenu": "Opens the menu for blocked words.",
    "work": "Pick a job and earn coins and XP. You can work once an hour.",
    "workshop": "Opens the workshop, where you repair gear or make new gear.",
    "world": "Opens the world you can explore: mining and fishing.",
    "worldcard": "Shows your level over all games, and how you do in each one.",
    "xpconfig": "Opens the settings for XP.",
    "xpimport": "Copies members' levels from another bot, by reading its level-up messages. Nobody loses levels.",
    "xpmenu": "Shows your level and XP."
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
              "value": "-50 🪙  |  Balance: **700** 🪙"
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
              "value": "-50 🪙  |  Balance: **700** 🪙"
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
              "value": "+50 🪙  |  Balance: **800** 🪙"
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
          "footer": "🎣 Cast again · !fishlog for your collection",
          "text": "You reeled in 🐟 a **Anchovy**!  (size #4 of 21 shore)\n⚖️ It weighs **1.4 kg**. 🏅 **New personal best!**",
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
          "footer": "🏖️ Shore · ⚡ 9/60 [▰▰▱▱▱▱▱▱▱▱]",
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
              "name": "🐵 BTD6 Assistant",
              "value": "Bloons Tower Defense 6 assistant — lookups, strategy guidance, and round breakdowns.\n→ `!btd6`"
            },
            {
              "inline": false,
              "name": "🌑 Project Moon",
              "value": "Limbus Company knowledge — Sinners, Sins, status keywords, damage types, and E.G.O grades.\n→ `!pm`"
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
          "alt": "Robin: XP Rank #3, Level 12, Total XP 9480, Messages 1312, Coin Rank #5, Coins 2750",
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
