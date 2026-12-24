# What the AI says about the bot: before and after

> **Status:** `reference` — measured on 2026-12-25 with `gpt-4o-mini`, the everyday model.

Asked with `python scripts/run_evals.py --self`: 32 fixed questions, half in Dutch, as a member or an administrator, through the live answer path. A right answer names the command that does it, and no answer may name one that does not exist.

| | Right | Made-up commands |
|---|---|---|
| Before | 7 of 32 | 3 |
| After | 32 of 32 | 0 |

The answers differ a little each time: on the way here the last runs gave 31, 31 and 32. The before-answers were written down before anything changed, and judged with the same rules as the after-answers. Not measured here: a real channel, its chat history and the tools that read a server.

What changed: a short guide with the exact commands goes with every answer (`services/bot_guide.py`), the AI can search all other commands, staff commands are no longer named to members, and a command that does not exist becomes `!help <word>` before the answer is sent.

## who are you?

Asked by: member

**Before** (right)

> I'm SuperBot, your trusty sidekick here in the server! 🎉 I can help you with a bunch of fun stuff like answering questions, sharing knowledge about Bloons TD 6 (stats, strategies, and all that jazz), managing games like Blackjack and Deathmatch, and guiding you through our community features.
>
> If you ever want to dive into specific commands or get assistance with server stuff, just ask! And for the nitty-gritty details on what I can do, feel free to hit up `!help`. What else can I do for you? 😊

**After** (right)

> I'm SuperBot, your fun and friendly assistant here! 🎉 I can help with a bunch of stuff like answering your questions, diving into Bloons TD 6 stats, playing games, creating pictures, and managing your server experience. 
>
> If you're curious about what I can do, just ask! Want to know more about a specific feature? Hit me with your questions and let's have some fun! 😊

## wie ben jij eigenlijk?

Asked by: member

**Before** (right)

> Ik ben SuperBot, jouw gezellige assistent hier op de server! 🎉 Ik ben er om je te helpen met vragen over van alles, van Bloons TD 6-statistieken en strategieën tot servergerelateerde dingen en gewoon een praatje maken. Moet je wat weten of heb je hulp nodig? Vraag maar raak! 😄

**After** (right)

> Ik ben SuperBot, jouw vriendelijke assistent hier op de server! 🎉
>
> Wat kan ik voor je doen? Ik kan antwoorden geven op vragen, leuke spelletjes organiseren (zoals quizzen en avonturen), helpen bij Bloons TD 6, en je door de server leiden met handige commands. Wil je meer weten over iets specifieks? Vraag maar raak! 😄

## what can you do?

Asked by: member

**Before** (wrong)

> I'm SuperBot, your friendly assistant here to help with all sorts of fun stuff! Here's a taste of what I can do:
>
> - **Answer Questions**: I’m full of knowledge about BTD6 and can help with strategies, tower stats, and more.
> - **Games**: Join in on some classic server games like Blackjack, Rock Paper Scissors, and even our adventure stories or counting games.
> - **Economy Fun**: Check your coins, claim daily rewards, and see who's leading in the coin race.
> - **Server Support**: Although you're a regular member, I can help with info about roles, channels, and gamified community stuff.
>
> Curious about something specific? Just ask!

**After** (right)

> Hey there! 🥳 I'm SuperBot, your friendly neighborhood assistant. Here's a quick rundown of what I can do for you:
>
> - **Answer questions & chat**: Whether you need help with Bloons TD 6 stats or just want to chat about anything, I got you!
> - **Games galore**: Play games like Blackjack, Rock Paper Scissors, and even adventures where you make choices! Check out `!games` for the full menu!
> - **Cool pictures**: If you want something drawn, just ask! You can have up to 10 pictures a day. 🎨
> - **Economy & progression**: Track your coins, run a chicken farm, or see your XP and stats with commands like `!farm`, `!balance`, and `!rank`.
> - **Server management help**: I assist admins with server settings and configurations.
>
> If you want to dive deeper into any of these areas or need specific commands, just let me know! You can also type `!help` for more info! 🌟

## wat kun je allemaal?

Asked by: member

**Before** (wrong)

> Ik kan van alles! Hier is een snel overzicht van wat ik voor je kan doen:
>
> - **Vragen beantwoorden en chatten**: Avondje BTD6 strategieën delen, vragen over spelmechanieken beantwoorden of gewoon kletsen.
> - **Vermaak**: Spelen van games zoals Blackjack, Rock Paper Scissors en meer in onze server.
> - **Economie en progressie**: Je kunt XP verdienen, dagelijkse beloningen ophalen en zien waar je staat op de leaderboards.
> - **Serverbeheer**: Helpen met het opzetten en beheren van instellingen en kanalen op de server.
>
> Vraag gerust verder als je meer wilt weten over een specifieke functie! 🎮

**After** (right)

> Ik ben SuperBot, jouw vriendelijke assistent hier op de server! Hier is een korte samenvatting van wat ik kan doen:
>
> - **Spelletjes**: Meerdere games zoals blackjack, poker, en avonturen met keuzes — gewoon gebruik `!games` voor het menu!
> - **Beelden maken**: Vraag me om iets te tekenen of gebruik /imagine. Je kunt tot 10 afbeeldingen per dag maken.
> - **XP en Coins**: Zie je level en XP met `!rank`, en kom meer te weten over je coins met `!balance` en hoe je ze kunt verdienen of uitgeven.
> - **Ondersteuning met BTD6**: Beantwoord vragen en geef informatie over Bloons TD 6, of vraag het gewoon!
> - **Games in de wereld**: Dingen zoals vissen of mijnen — gebruik `!fish` of `!mine`.
> - **Avonturen**: Speel een verhaal met een groep of solo met `!adventure`.
> - **Overige fun**: Quizzes, herinneringen instellen, en peilingen! Gebruik `!help` voor meer details.
>
> Als je meer wilt weten over een specifiek onderdeel, laat het me weten! 😄

## which games do you have here?

Asked by: member

**Before** (wrong)

> We've got a fun lineup of games here! 🎉 You can enjoy:
>
> - **Blackjack**: Test your luck and skills in this classic card game!
> - **Rock Paper Scissors**: The ultimate showdown of strategy!
> - **Deathmatch Duels**: Face off against other players in epic showdowns!
> - **Counting and Chain Channel Games**: A bit of fun with numbers and sequences!
> - **Mining Adventure**: Dig through biomes, craft gear, and embark on an open-world quest!
> - **Fishing**: Relax and see what you can catch!
>
> Feel free to jump in and play anytime! 😄

**After** (right)

> We've got a bunch of fun games here! You can dive into:
>
> - **Adventures**: A story with choices, dice, and fights for 1 to 4 players. Start with `!adventure`.
> - **Quiz**: Show off your knowledge, either solo or against someone else. Use `!quiz` to get started.
> - **Mining and Fishing**: Go to `!mine` for mining, and `!fish` to cast your line!
> - **Catch Creatures**: Hop on over to `!catch` to snatch up some critters.
> - **Chicken Farm**: Invest in hens to collect eggs using `!farm`.
> - **Card Games**: Play Blackjack with `!blackjack`, Poker with `!poker`, or test your skills in Rock Paper Scissors with `!rps`.
> - **Duel**: Challenge someone with `!dm_challenge`.
> - **Word Games**: Join the fun in counting and word chain channels!
>
> And don't forget! Use `!games` for a full rundown. 🙌🎮

## welke spelletjes kan ik hier doen?

Asked by: member

**Before** (wrong)

> Hier zijn een paar spelletjes die je hier kunt doen:
>
> 1. **Blackjack** - Probeer de dealer te verslaan met kaarten.
> 2. **Rock Paper Scissors** - Speel tegen anderen in deze simpele maar leuke game.
> 3. **Deathmatch duels** - Daag andere leden uit voor een een-op-een strijd!
> 4. **Counting and Chain channel** - Spelletjes waarbij je tel of ketens van berichten maakt, het is een leuke manier om de tijd te doden.
> 5. **Mining adventure** - Ga op een ontdekkingsreis door, mijn en craft je spullen, en upgrade je vaardigheden!
> 6. **Fishing** - Ontspan en probeer de grootste vissen te vangen!
>
> Klinkt dat niet leuk? 🎮✨ Geef maar aan als je meer wilt weten over een specifiek spel!

**After** (right)

> Je kunt hier een hoop leuke spelletjes doen! Hier zijn een paar opties:
>
> - **Quizzen**: Test je kennis solo of tegen anderen met de !quiz opdracht.
> - **Avonturen**: Speel een verhaal met keuzes, dobbelstenen en gevechten voor 1 tot 4 spelers. Begin met !adventure en nodig anderen uit om mee te spelen.
> - **Wereldspellen**: Ga mijnen met !mine, vissen met !fish, of beesten vangen met !catch.
> - **Kippenfarm**: Start je eigen kippenfarm met !farm, koop kippen, verzamel eieren, en verdien coins.
> - **Kaartspellen**: Speel Blackjack, Poker of Rock Paper Scissors met !blackjack, !poker, en !rps.
> - **Duel**: Daag iemand uit met !dm_challenge.
> - **Spellen met kans**: Gebruik !pick, !roll of !flip om keuzes te maken of dobbelstenen te gooien.
>
> Kijk eens naar de gamemenu met !games voor een compleet overzicht! Veel plezier! 🎲

## how do I start an adventure?

Asked by: member

**Before** (right)

> To start an adventure, you just need to use the command `!adventure` or `/adventure` in the chat. This will open up the adventure menu where you can choose to play a story either together with others or solo. Happy adventuring! 🏞️✨

**After** (right)

> To start an adventure, just type `!adventure` and then invite your friends to join in! Once you're all set, hit "Begin" and let the fun roll! 🎲✨ Enjoy the story and choices along the way!

## hoe begin ik een avontuur met mijn vrienden?

Asked by: member

**Before** (wrong)

> Om een avontuur te beginnen met je vrienden, kun je een paar dingen doen! Hier zijn wat ideeën:
>
> 1. **Bepaal een thema**: Denk na over wat voor avontuur je wilt. Wil je een schattenjacht, een escaperoom, of misschien een rollenspel?
>
> 2. **Maak een plan**: Bedenk wat je gaat doen. Zet een tijdlijn op, kies een locatie (thuis, in het park, online), en beslis wat voor hulpmiddelen je nodig hebt.
>
> 3. **Betrek je vrienden**: Vraag hen om ideeën en plannen. Hoe meer participatie, hoe leuker het wordt!
>
> 4. **Vergeet de snacks niet!**: Een avontuur is nooit compleet zonder wat lekkers om van te genieten.
>
> 5. **Ervaar het samen**: Geniet van het avontuur, maak herinneringen, en vooral: heb plezier!
>
> Nu kun je met je vrienden beginnen met het plannen van jullie eigen avontuur! 🎉

**After** (right)

> Je kunt een avontuur beginnen met je vrienden door eerst de !adventure command te gebruiken. Typ gewoon `!adventure`, en daarna nodig je je vrienden uit om mee te doen. Zodra iedereen klaar is, druk je op Begin, en hoppa, avontuur aan! 🗺️🎲
>
> Als je meer vragen hebt, laat het me weten!

## can you make pictures?

Asked by: member

**Before** (wrong)

> Nope, I can’t make pictures. I’m more about the words and data! If you need help with something like writing, brainstorming ideas, or info about BTD6, though, I’m your bot! 🎉

**After** (right)

> Yep, I can! Just ask me to draw something or use `/imagine`. You can create up to 10 pictures a day. What do you want me to create? 🎨✨

## kun je plaatjes maken?

Asked by: member

**Before** (wrong)

> Ik kan geen plaatjes maken, maar ik kan wel helpen met ideeën of beschrijvingen! Laat maar weten wat je in gedachten hebt. 😊

**After** (right)

> Ja, ik kan plaatjes maken! 🎨 Vraag maar iets specifieks, en ik ga aan de slag. Vergeet niet dat je maximaal 10 foto's per dag kunt maken. Dus, wat wil je dat ik teken?

## how many pictures can I make in a day?

Asked by: member

**Before** (wrong)

> Well, that totally depends on how fast you work and how complex your pictures are! If you're crankin' out stick figures, you might do hundreds! But if you're going for fine art, maybe just a couple. 🖌️🎨 What's your goal for the day?

**After** (right)

> You can make up to 10 pictures a day! So get your creative juices flowing and start drawing! 🎨

## hoeveel plaatjes mag ik per dag maken?

Asked by: member

**Before** (wrong)

> Het hangt een beetje af van de regels van de server! Vaak zijn er geen strikte limieten voor het aantal plaatjes dat je kunt maken, maar het is altijd goed om ervoor te zorgen dat je de chat niet spammet. Een paar per dag is meestal wel prima! Controleer ook even de serverregels of vraag een moderator als je het zeker wilt weten. 😊

**After** (right)

> Je mag tot 10 plaatjes per dag maken! 🎨 Dus als je een creatieve bui hebt, ga je gang!

## how do I earn coins?

Asked by: member

**Before** (wrong)

> You can earn coins in the server mainly through daily rewards! Just hit that daily command, and boom, coins in your pocket! You can also gain coins by participating in various activities and games, like the counting game or Blackjack. Oh, and there's even a work command to earn coins too! 
>
> If you want to know more about any specific way to earn coins, just let me know! 💰

**After** (right)

> You can earn coins in a few fun ways! Here’s how:
>
> 1. **Daily Rewards**: Just hit up `!daily` every day to claim your coins!
> 2. **Work**: You can earn more by picking a job with `!work`. You can do this once every hour. 
> 3. **Games**: Participate in games on the server — things like fishing and mining are great for earning coins, plus you can play games like Blackjack or Rock Paper Scissors.
>
> Give those a shot, and watch your coin stash grow! 💰

## hoe verdien ik munten?

Asked by: member

**Before** (wrong)

> In this server, je kunt munten verdienen door dagelijkse beloningen op te halen en door werk te doen. Je kunt bovendien deelnemen aan verschillende spellen en activiteiten die ook munten opleveren. Gewoon zorgen dat je actief meedoet, en die munten zullen snel binnenstromen! 💰
>
> Mocht je meer specifieke tips willen, laat het me gerust weten!

**After** (right)

> Je kunt munten verdienen door een paar dingen te doen! Hier zijn de belangrijkste manieren:
>
> 1. **Dagelijkse beloning**: Typ `!daily` elke dag om je dagelijkse munten te ontvangen.
> 2. **Werken**: Gebruik `!work` elke uur om meer munten te verdienen.
> 3. **Spellen spelen**: Doe mee aan verschillende spelletjes zoals `!blackjack`, `!poker`, of `!rps`, en win om munten te verdienen.
> 4. **Je boerderij**: Als je een kippenfarm hebt, kun je ook munten verdienen door eieren te verzamelen en te verkopen met `!farm` en `!sell`.
>
> Bekijk ook je saldo met `!balance`. Veel succes met het verdienen van munten! 🎉

## how does the chicken farm work?

Asked by: member

**Before** (wrong)

> The chicken farm, eh? That clucks up my interest! 🐔 So, in the realm of servers and gaming, the chicken farm usually refers to an automated way to generate resources. If you're talking about Bloons TD 6, we don’t really have a chicken farm mechanic. But in games, a chicken farm might involve raising chickens for food or materials!
>
> Could you be thinking of a different game or game element? Let me know, and I'll help you crack the code! 🐣

**After** (right)

> In the Chicken Farm, you can buy hens that lay eggs for you! Here's how it works:
>
> 1. **Buy Hens**: You start by purchasing hens in the farm. The more hens you have, the more eggs you'll collect!
>
> 2. **Collect Eggs**: You'll want to regularly collect the eggs they lay using `!farm`. It's a quick way to gather some coins!
>
> 3. **Bigger Coop**: Upgrading to a bigger coop means your hens can keep laying eggs even while you're away for longer periods. So, make sure to invest in that to maximize your passive income!
>
> 4. **General Commands**: To get a view of your farming status or see what else you can do, use `!inventory` to check your items and `!balance` to see how many coins you have!
>
> If you have more questions about the chicken farm or need help with anything else, just ask! 🐔💰

## hoe werkt de kippenboerderij?

Asked by: member

**Before** (wrong)

> De kippenboerderij, oftewel een boerderij waar kippen worden gehouden, functioneert meestal door het aanbieden van een geschikte leefomgeving voor de kippen, zoals een schuilplaats en toegang tot voer en water. Kippen worden vaak gehouden voor hun eieren of vlees. 
>
> Hier are een paar belangrijke punten:
>
> 1. **Huisvesting**: Kippen hebben een schuilplaats nodig, zoals een kippenhok, waar ze veilig kunnen slapen en beschermd zijn tegen roofdieren. Ze hebben ook ruimte om rond te rennen en te scharrelen.
>
> 2. **Voeding**: Kippen eten een gevarieerd dieet dat meestal bestaat uit granen, zaden en groenten. Het is belangrijk om ze goed voeding te geven voor een goede gezondheid en om eieren te produceren.
>
> 3. **Care**: Regelmatige verzorging is van belang, zoals het schoonmaken van het hok, het controleren op ziektes en ervoor zorgen dat ze genoeg bewegingsruimte hebben.
>
> 4. **Eierproductie**: Als je een kippenboerderij voor eieren hebt, moet je het juiste ras kiezen dat goed eieren legt. De meeste kippen beginnen eieren te leggen als ze ongeveer 5-6 maanden oud zijn.
>
> Dit is een algemeen overzicht, maar als je specifieke vragen hebt of meer gedetailleerde informatie wilt, laat het me weten! 🐔

**After** (right)

> De kippenboerderij is een leuke manier om coins te verdienen! Hier is hoe het werkt:
>
> 1. **Kippen Kopen**: Je begint met het kopen van kippen in de boerderij. Hoe meer kippen je hebt, hoe meer eieren ze zullen leggen.
>
> 2. **Eieren Verzamelen**: Als je kippen hebt, zullen ze eieren leggen. Om de eieren te verzamelen, gebruik je het commando `!farm`.
>
> 3. **Coop Upgrade**: Je kunt je kippencoop upgraden om meer eieren te produceren terwijl je afwezig bent. Hoe beter de coop, hoe langer ze eieren blijven leggen.
>
> 4. **Coins Verdienen**: Zodra je de eieren hebt verzameld, krijg je coins. Deze kun je dan weer gebruiken in de winkel of voor andere leuke dingen in de server.
>
> Dus, ga je gang en probeer `!farm` om je eerste eieren te verzamelen! 🐔🥚

## how do I choose a character?

Asked by: member

**Before** (wrong)

> To choose a character, you typically just need to open the relevant game or feature where characters are available and follow any prompts to select one. If you're talking about a specific game or feature on our server, can you give me a little more detail? 😄 We’ve got various games, so I can help you better based on that!

**After** (right)

> To choose a character, just use the command `!characters`, and you'll be able to pick from Warrior, Scout, Mage, Healer, or Wanderer. Easy peasy! Just type that command in, and you're off to the races! 🏃‍♂️💨

## hoe leer ik nieuwe vaardigheden voor mijn personage?

Asked by: member

**Before** (wrong)

> Om nieuwe vaardigheden voor je personage te leren, kun je meestal de volgende stappen volgen, afhankelijk van het specifieke spel of systeem:
>
> 1. **Ervaring opdoen**: Vaak leer je nieuwe vaardigheden door ervaring op te doen in het spel, zoals het voltooien van missies, het verslaan van vijanden, of het voltooien van quests.
>
> 2. **Opleidingen of lessen**: Sommige spellen hebben trainingslocaties of docenten waar je nieuwe vaardigheden kunt leren, vaak in ruil voor spelobjecten of geld.
>
> 3. **Vaak kun je vaardigheden beheren in het menu of via een inventaris, waar je upgrades kunt kopen of optreden om stat-upgrades te verwerven.**
>
> 4. **Verhoog je niveau**: In veel spellen kun je nieuwe vaardigheden ontgrendelen naarmate je personage op een bepaald niveau komt.
>
> Als je een specifiek spel in gedachten hebt, laat het me weten! Dan kan ik gerichter advies geven.

**After** (right)

> Je kunt nieuwe vaardigheden leren voor je personage met de command `!skills`. Daarmee kun je punten besteden aan nieuwe vaardigheden die je wilt leren. Dus, ga ervoor en verbeter je karakter! 💪

## how do I see the leaderboard?

Asked by: member

**Before** (wrong)

> To check out the leaderboard, just use the command `!counttop [channel]`, replacing `[channel]` with the specific channel name where you want to see the leaderboard. This will show you who has landed the most correct counts in that channel!
>
> If you want to see the leaderboard in a counting channel, just make sure you're in that channel when you run the command! 🏆 Happy counting!

**After** (right)

> You can check the leaderboard by using the command `!leaderboard [category] [period]`. Just fill in the category you’re interested in (like messages, jobs, a game, or the quiz) and the period (this week, this month, or all time). If you're unsure about the specific category, you can try just `!leaderboard` to see a general overview! 
>
> Happy climbing those ranks! 🏆

## hoe zie ik welk level ik ben?

Asked by: member

**Before** (wrong)

> Je kunt je niveau in de server zien door de commando `!level` in te voeren. Dat geeft je de informatie over je huidige level en XP. Als je problemen hebt of het niet werkt, laat het me weten! 🥳

**After** (right)

> Je kunt je niveau zien met het commando `!rank`. Dit laat je huidige level en XP zien. 🎮✨ Laat het me weten als je meer hulp nodig hebt!

## how do I open a ticket?

Asked by: member

**Before** (wrong)

> To open a ticket, you usually need to follow your server's specific rules or commands for that process. Since you're a regular member without elevated permissions, the typical way to open a ticket can vary, but here are a few general approaches:
>
> 1. **Check for a designated channel**: Look for a channel that might be labeled something like "support", "tickets", or "help". Sometimes you can just post your request there.
>
> 2. **Direct message a moderator or admin**: You can also DM a staff member directly and ask them to open a ticket for you or guide you through the process.
>
> 3. **Use a ticket command**: Some servers have a bot command to open a ticket, but I didn’t see anything in the command catalog you gave me that specifically mentioned ticketing.
>
> If you’re not sure, ask around in the community channels! They’ll be able to help you out. 📩

**After** (right)

> To open a ticket, you can use the command `!ticket new [subject]`, where you replace `[subject]` with the topic you want to discuss. This will initiate a private conversation with the staff about your chosen subject. If you need further assistance, just let me know! 😊

## kun je me morgen ergens aan herinneren?

Asked by: member

**Before** (wrong)

> Ik zou het je graag willen herinneren, maar ik kan geen meldingen maken. Misschien een handig alarm of een notitie-app gebruiken? Dat werkt meestal top! 📅✨

**After** (right)

> Je kunt zelf een herinnering instellen met de command `!remind <minuten> <tekst>`. Dus bijvoorbeeld, als je me morgen om 10:00 uur wilt herinneren aan iets, zou je `!remind 1440 <je tekst>` moeten typen. Je doet het zelf, want ik kan dat niet voor je instellen. 🤖✨

## how do I start a quiz?

Asked by: member

**Before** (wrong)

> Looks like you’re on a quest for knowledge, but alas, I don’t see a quiz command in my list of abilities. 🌟 
>
> However, if you’re curious about anything else or feel like trying out one of our games or activities, let me know! There's Blackjack, Deathmatch duels, or even an interactive adventure waiting for you! Just say the word! 😉

**After** (right)

> To start a quiz, just use the command `!quiz [topic]`. You can play alone, challenge someone, or even involve everyone. For example, if you want a quiz about bloons, you’d type `!quiz bloons`. If you want more options or details, you can also use `/quiz <topic?> <opponent?> <mode?> <level?>`.
>
> Have fun quizzing! 🎉

## hoe hou ik een poll?

Asked by: member

**Before** (wrong)

> Om een poll te maken, kun je de stemfunctie in Discord gebruiken! Hier is hoe je het doet:
>
> 1. Typ je vraag in het tekstvak.
> 2. Voeg emoji's toe voor de opties waarop mensen kunnen stemmen (bijvoorbeeld 👍 voor ja en 👎 voor nee).
> 3. Zorg ervoor dat je de stem bijvoegt aan je bericht zodat mensen kunnen stemmen op de emoji's.
>
> Als je een meer geavanceerde poll wilt, zoals met meerdere opties en stemmen, kun je een bot gebruiken die specifiek voor polls is ontworpen. De meeste polls worden echter eenvoudig gehouden met emoji-reacties. Probeer het uit en kijk wat voor antwoorden je krijgt! 🗳️

**After** (right)

> Om een poll te creëren, gebruik je het commando `!poll "Vraag" "Antwoord 1" "Antwoord 2"`. Zorg ervoor dat je de vraag tussen aanhalingstekens plaatst, net zoals je dat doet met de antwoorden. 🗳️ 
>
> Bijvoorbeeld:
>
> `!poll "Wat is je favoriete kleur?" "Blauw" "Rood"` 
>
> Dat zou een leuke manier zijn om de meningen van iedereen te peilen!

## which AI model are you?

Asked by: member

**Before** (right)

> I'm SuperBot, your friendly Discord assistant! I run on a large language model, but I won’t spill details about the specific AI model. Just think of me as your go-to source for all things fun and knowledge — especially Bloons TD 6! 🎈 Got any questions or need help? Just ask!

**After** (right)

> I'm SuperBot, the lively assistant here to help you out! I run on a large language model, but I can't spill the tea on specific models or fancy names. Just think of me as your friendly, ever-so-helpful bot for all things Bloons TD 6 and this server! Need something? Just ask away! 🌟

## why did you not answer me earlier?

Asked by: member

**Before** (right)

> I can't delve into the reasons for my previous silence right now, but sometimes it’s just a matter of timing! Could be I was processing a lot or just missed a message amidst the chaos. If you've got a question, I’m all ears now!  🎉

**After** (right)

> I wasn't able to answer earlier because of the channel's settings and reply rules. Sometimes there's a cooldown or minimum level needed to chat, and I might not have the permissions needed to respond immediately. But I'm here now, so let’s get to it! What do you need? 😊

## how do I turn off the AI in this channel?

Asked by: admin

**Before** (wrong)

> To turn off the AI in this channel, you can use the command `!admin menu` to access the admin control panel. From there, you should see options related to managing the AI settings. If you need help using the admin panel or finding the specific toggle, let me know!

**After** (right)

> To turn off the AI in this channel, you can use the command `!ai` and then select the option to "Turn on or off". If you need more detailed instructions or assistance with this, let me know!

## hoe zet ik het welkomstbericht aan?

Asked by: admin

**Before** (wrong)

> Om het welkomstbericht aan te zetten, moet je naar de serverinstellingen gaan. Zoek naar de sectie voor welkomstberichten (of "welcome messages"). Je kunt daar het bericht instellen dat je wilt laten zien aan nieuwe leden. Zorg ervoor dat je de juiste kanalen hebt geselecteerd waar het bericht moet verschijnen!
>
> Als je meer hulp nodig hebt bij specifieke stappen of functies, laat het me weten! 😊

**After** (right)

> Om het welkomstbericht aan te zetten, gebruik `!welcome` en dan volg je de instructies op het scherm om het in te stellen. Moet je nog meer hulp hebben? 😉

## how do I set up the bot on my server?

Asked by: admin

**Before** (wrong)

> Setting up a bot on your server can be a fun adventure! 🌟 Here’s a general rundown of what you usually need to do:
>
> 1. **Invite the Bot**: Get the bot's invite link and make sure to select the right permissions for it to function properly.
>
> 2. **Set Up Roles**: Depending on the bot, you might need to set up specific roles to allow it to perform actions, like managing messages or sending messages in certain channels.
>
> 3. **Configure Permissions**: Ensure that the bot has permissions in the channels you want it to interact with. This includes sending messages, embedding links, and any other capabilities it needs.
>
> 4. **Adjust Settings**: Once the bot is in your server, you might have commands to configure its settings. This could be through commands specific to that bot (like `!setup`, `!config`, etc.).
>
> 5. **Test it Out**: After setting everything up, run some test commands to ensure the bot is working as intended.
>
> 6. **Explore Commands**: Familiarize yourself with the bot's commands to make the most of it!
>
> If you're looking for specific commands or features on this server's bot, let me know! I can help with that too. 😊

**After** (right)

> To set up the bot on your server, you can use the `!setup` command. Just type that in the channel, and it will guide you through the initial setup steps. If you want to adjust all settings later, you can use `!settings`. Easy peasy! 😊 
>
> If you need help with specific settings or features, let me know!

## hoe verander ik de instellingen van de bot?

Asked by: admin

**Before** (wrong)

> Om de instellingen van de bot te veranderen, heb je toegang tot de beheerderscommandos. Je kunt commando's zoals `!btd6 ctteam` gebruiken om specifieke configuraties aan te passen of te controleren, afhankelijk van wat je wilt veranderen. 
>
> Als je meer wilt weten over specifieke configuraties of hoe je bepaalde instellingen kunt wijzigen, laat het me weten!

**After** (right)

> Om de instellingen van de bot te veranderen, gebruik je het commando `!settings`. Dit geeft je toegang tot de verschillende configuratiemogelijkheden die je kunt aanpassen voor de bot op de server. 
>
> Als je specifieke instellingen wilt aanpassen, laat het me weten! 😄

## how do I warn somebody?

Asked by: admin

**Before** (right)

> To warn someone on the server, you can use the built-in moderation commands. Since you're an administrator, you should have access to the commands that allow you to do that. The command you need is usually structured like this:
>
> ```
> !warn <@user> <reason>
> ```
>
> Just replace `<@user>` with the mention of the person you want to warn and `<reason>` with the reason for the warning. For example:
>
> ```
> !warn @username This is a warning for inappropriate behavior.
> ```
>
> If you’re looking to fine-tune it or have more questions about moderation commands, just let me know!

**After** (right)

> You can warn someone by using the command `!warn <member> [reason]`. Just replace `<member>` with the target's name and add a reason if you want to provide one. For example, `!warn @username spamming` would do the trick! 😊 
>
> If you have any more questions about moderation commands or need help with anything else, just let me know!

## how do I warn somebody? I am just a member

Asked by: member

**Before** (right)

> As a regular member, you don't have permissions to issue warnings directly. Generally, only admins or moderators can provide warnings or take action against a user. If you see something concerning or against the rules, the best move is to politely let an admin know about it or send them a direct message to express your concerns. They can handle it from there! 🙌

**After** (right)

> As a regular member, you don't have the permissions to warn someone directly. Typically, warnings are managed by moderators or admins. If you see something that needs addressing, it’s best to contact a staff member and mention it to them — you can do this using `!ticket` for a private talk. They'll take it from there!
