/* ============================================================================
   SuperBot public site — hash router + views
   ----------------------------------------------------------------------------
   Vanilla JS, no build step. Renders into #app from window.SBDATA (/data.js)
   with the program design system (/ds/ds.js + CSS).

   Two visitors: somebody who never heard of the bot (home, the preview chat,
   get started) and somebody who has it (commands by job, manage my server).
   GUIDE holds the hand-written jobs and examples, PREVIEW what the bot's own
   code answered. Nothing here calls the bot or an AI.
   ========================================================================== */
(function () {
  "use strict";
  const D = window.SBDATA;
  const S = window.SBDS;
  const app = document.getElementById("app");
  const esc = S.esc;
  const icon = S.icon;

  /* additive families may be absent if a stale data.js is loaded — degrade */
  const ALL_FEATURES = D.FEATURES || [];
  /* maintenance of the bot itself: reachable by link, not advertised */
  const FEATURES = ALL_FEATURES.filter((f) => !["admin", "diagnostic", "ux_lab", "games"].includes(f.key));
  const BUILD = D.BUILD || {};
  const ADD_URL = D.ADD_URL || "#/start";
  const GUIDE = D.GUIDE || { goals: [], problems: [], scenes: [] };
  /* not played in Discord: knowledge about games people play elsewhere */
  const HELPERS = Object.entries(GUIDE.helpers || {}).map(([id, h]) => ({ id, ...h }));
  const SCENES = (D.PREVIEW || {}).scenes || {};
  const MANAGE_URL = D.MANAGE_URL || "";
  const byGoal = (id) => GUIDE.goals.find((g) => g.id === id);
  /* command name -> its entry in the guide, and the job it belongs to */
  const guided = new Map();
  GUIDE.goals.forEach((g) => g.commands.forEach((c) => guided.set(c.command, { ...c, goal: g })));
  const byFeature = (key) => ALL_FEATURES.find((f) => f.key === key);
  const featuresInArea = (id) => FEATURES.filter((f) => f.area === id);
  const REPO = "https://github.com/menno420/superbot";

  /* ── shared chrome ───────────────────────────────────────── */
  const crumb = (parts) =>
    `<nav class="sb-crumb" aria-label="Breadcrumb">${icon("back", "currentColor", 15)} ${parts
      .map((p, i) => (i ? `<span class="sep" aria-hidden="true">/</span>` : "") +
        (p.href ? `<a href="${p.href}">${esc(p.label)}</a>` : `<span aria-current="page">${esc(p.label)}</span>`))
      .join(" ")}</nav>`;

  const pageHero = (eyebrow, titleHtml, lead, opts) => {
    opts = opts || {};
    return `<div class="sb-page-hero" style="--c:${opts.color || "var(--sb-brand)"}">
      <div class="glow-top" aria-hidden="true"></div>
      <div class="head-row">
        <div>${eyebrow ? `<span class="sb-ey"><span class="dot">▸</span> ${esc(eyebrow)}</span>` : ""}<h1>${titleHtml}</h1>${lead ? `<p class="sb-lead">${esc(lead)}</p>` : ""}</div>
        ${opts.more ? `<a class="sb-more" href="${opts.more.href}">${esc(opts.more.label)}</a>` : ""}
      </div>
    </div>`;
  };

  const buildDate = BUILD.committed_at ? S.fmt.date(BUILD.committed_at.slice(0, 10)) : "";
  const footer = `
    <footer class="sb-footer"><div class="sb-wrap sb-footer-in">
      <span>SuperBot is a hobby project, made with care.${buildDate ? ` Site updated ${esc(buildDate)}.` : ""}</span>
      <span class="right">
        <a href="#/changelog" data-nav="changelog">What's new</a>
        <a href="#/status" data-nav="status">Is it online?</a>
        <a href="/submit">Report a problem</a>
        <a href="${REPO}" rel="noopener">Source code</a>
      </span>
    </div></footer>`;

  const suggestCta = (about) => `
    <p class="v2-report"><a class="sb-btn sb-btn-ghost sb-btn-sm" href="/submit?about=${encodeURIComponent(about)}">${icon("comment", "currentColor", 15)} Something wrong or missing? Tell us</a></p>`;

  const who = (c) => (c.permissions === "anyone" ? "Everyone" : c.permissions);

  const cmdRow = (c) => {
    if (!c) return "";
    const g = guided.get(c.name);
    return `<a class="sb-cmdrow" href="#/command/${encodeURIComponent(c.name)}">
      <code>${esc(typed(c))}</code>
      <span class="desc">${esc(g ? g.does : c.summary)}</span>
      <span class="end">${c.permissions !== "anyone" ? `<span class="sb-badge sb-badge-neutral">${esc(shortWho(c))}</span>` : ""}<span class="chev" aria-hidden="true">${icon("chevron", "currentColor", 16)}</span></span>
    </a>`;
  };
  const typed = (c) => (/^[+-]/.test(c.name) ? c.name : (c.usage[0] === "/" ? "/" : "!") + c.name);
  const shortWho = (c) => (/^Admin/.test(c.permissions) ? "Admins" : "Staff");

  /* A trial works, but something about it is not proven yet. */
  const trialBadge = (f) => (f.stage === "trial" ? ' <span class="sb-badge sb-badge-warn">Trial</span>' : "");
  const trialPanel = (f) => (f.stage === "trial" ? `<div class="sb-panel"><h2>This is a trial</h2><p>It works, but it is not proven yet. ${esc(f.why_trial || "")}</p></div>` : "");
  /* These have a page of their own in the control panel. */
  const demoOf = (f) => ({ automod: "/demo/filters", image_moderation: "/demo/filters", role: "/demo/role-menus" }[f.key] || "/demo");
  /* The areas before the sections of December 2026; old links still work. */
  const OLD_AREAS = { moderation: "server", admin: "server", management: "server", economy: "members", community: "members", progression: "members", utility: "members" };

  const featCard = (f) => {
    const a = D.byArea(f.area);
    const color = a ? a.color : "var(--sb-brand)";
    return `<a class="sb-card sb-card-hover sb-feat v2-feature-card" href="#/feature/${encodeURIComponent(f.key)}" style="--c:${color}">
      <span class="corner" aria-hidden="true"></span>
      <div class="sb-feat-top"><span class="sb-tile"><span class="emoji" aria-hidden="true">${esc(f.emoji || "✨")}</span></span><span class="sb-feat-cat">${esc(a ? a.name : f.area)}</span>${trialBadge(f)}</div>
      <h3>${esc(f.name)}</h3>
      <p>${esc(clip(f.description, 110))}</p>
      <div class="meta"><span class="go">Open →</span></div>
    </a>`;
  };

  const emojiTile = (key) => `<span class="sb-tile"><span class="emoji" aria-hidden="true">${esc((byFeature(key) || {}).emoji || "🎮")}</span></span>`;
  const playCard = (href, color, key, name, text, command, go) => `
    <a class="sb-card sb-card-hover sb-feat v2-feature-card" href="${href}" style="--c:${color}">
      <span class="corner" aria-hidden="true"></span>
      <div class="sb-feat-top">${emojiTile(key)}${trialBadge(byFeature(key) || {})}</div>
      <h3>${esc(name)}</h3>
      <p>${esc(text)}</p>
      <div class="meta"><code class="sb-mono" style="color:var(--sb-brand-ink)">!${esc(command)}</code><span class="go">${go} →</span></div>
    </a>`;
  const gameCard = (g) => playCard(`#/game/${encodeURIComponent(g.id)}`, g.color, g.id, g.name, g.tagline, g.command, "How to play");
  const helperCard = (h) => playCard(`#/feature/${encodeURIComponent(h.id)}`, "var(--sb-brand)", h.id, h.name, h.text, h.command, "How it works");

  const cap = (t) => String(t).charAt(0).toUpperCase() + String(t).slice(1);
  function clip(s, n) {
    s = String(s || "");
    if (s.length <= n) return s;
    return s.slice(0, n).replace(/\s+\S*$/, "") + "…";
  }

  function notFound(msg) {
    return `<div class="sb-view"><section class="sb-section"><div class="sb-wrap-narrow" style="text-align:center;padding:60px 0">
      <h2 style="font-size:30px">Nothing here</h2>
      <p style="color:var(--sb-ink-3);margin-top:10px">${esc(msg || "That page doesn't exist.")}</p>
      <div class="sb-row" style="justify-content:center;margin-top:24px"><a class="sb-btn sb-btn-primary" href="#/">Back home</a><button class="sb-btn sb-btn-ghost" data-palette-open>Search instead</button></div>
    </div></section>${footer}</div>`;
  }

  /* ── preview chat ────────────────────────────────────────── */
  /* The bot's own replies, recorded by scripts/export_site_preview.py. */
  const discordText = (t) =>
    esc(t)
      .replace(/`([^`]+)`/g, "<code>$1</code>")
      .replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>")
      .replace(/\*(.+?)\*/g, "<em>$1</em>")
      .replace(/\|\|(.+?)\|\|/g, '<span class="v2-hidden-card">$1</span>')
      .replace(/(^|[\s(])@(\w+)/g, '$1<span class="v2-mention">@$2</span>')
      .replace(/\n/g, "<br>");

  function botReply(step) {
    const e = step.embed;
    const fields = e && e.fields ? `<div class="v2-fields">${e.fields.map((f) => `<div class="${f.inline ? "in" : ""}"><strong>${discordText(f.name)}</strong><span>${discordText(f.value)}</span></div>`).join("")}</div>` : "";
    return `${step.text ? `<div class="v2-text">${discordText(step.text)}</div>` : ""}
      ${e ? `<div class="v2-embed" style="--e:${esc(e.color || "#4ade80")}">
        ${e.title ? `<strong class="t">${discordText(e.title)}</strong>` : ""}
        ${e.text ? `<div>${discordText(e.text)}</div>` : ""}${fields}
        ${e.image ? `<img src="/v2/img/${esc(e.image)}" alt="${esc(e.alt || "")}" />` : ""}
        ${e.footer ? `<small>${esc(e.footer)}</small>` : ""}</div>` : ""}
      ${step.buttons ? `<div class="v2-btns">${step.buttons.map((b) => `<button type="button" class="v2-dbtn ${esc(b.style)}" ${b.next ? `data-next="${esc(b.next)}"` : "disabled"}>${esc(b.label)}</button>`).join("")}</div>` : ""}`;
  }
  const line = (name, face, cls, body) => `<div class="v2-msg"><span class="v2-face ${cls}" aria-hidden="true">${face}</span><div class="v2-body"><span class="v2-name">${esc(name)}${cls === "bot" ? ` <span class="v2-app">APP</span>` : ""}</span>${body}</div></div>`;

  function previewChat(first, only) {
    const scenes = GUIDE.scenes.filter((x) => !only || only.includes(x.scene));
    return `<div class="v2-chat" data-chat="${esc(first)}">
      <div class="v2-chat-top"><span># general</span><span class="v2-label">Preview: real replies, made-up members</span></div>
      <div class="v2-chat-log" aria-live="polite" data-log></div>
      <div class="v2-chat-pick" role="group" aria-label="Try a command">
        ${scenes.map((x) => `<button type="button" class="sb-pill" data-scene="${esc(x.scene)}" aria-pressed="false">${esc(x.label)}</button>`).join("")}
      </div>
    </div>`;
  }
  function wireChat(root) {
    root.querySelectorAll("[data-chat]").forEach((chat) => {
      const log = chat.querySelector("[data-log]");
      let timer = 0;
      const step = (scene, name) => {
        clearTimeout(timer);
        const now = (SCENES[scene] || {})[name];
        if (!now) return;
        log.querySelector("[data-reply]").innerHTML = botReply(now);
        log.querySelectorAll("[data-next]").forEach((b) => b.addEventListener("click", () => {
          const next = b.getAttribute("data-next");
          step(scene, next);
          const again = log.querySelector("[data-next]");
          if (again) again.focus({ preventScroll: true });
        }));
        if (now.then) timer = setTimeout(() => { if (log.isConnected) step(scene, now.then); }, 1800);
      };
      const open = (scene) => {
        const x = GUIDE.scenes.find((y) => y.scene === scene);
        if (!x) return;
        chat.querySelectorAll("[data-scene]").forEach((b) => b.setAttribute("aria-pressed", String(b.getAttribute("data-scene") === scene)));
        const by = x.as || "You";
        log.innerHTML = (x.say ? line(by, esc(by[0]), "you", `<div class="v2-text">${discordText(x.say)}</div>`) : `<div class="v2-joined">→ ${esc(x.note || "")}</div>`)
          + line("SuperBot", "🤖", "bot", `<div data-reply></div>`);
        step(scene, "start");
      };
      chat.querySelectorAll("[data-scene]").forEach((b) => b.addEventListener("click", () => open(b.getAttribute("data-scene"))));
      open(chat.getAttribute("data-chat"));
    });
  }

  /* ── home ────────────────────────────────────────────────── */
  const goalCard = (g) => `<a class="sb-card sb-card-hover v2-goal" href="#/do/${esc(g.id)}"><span class="emoji" aria-hidden="true">${g.emoji}</span><span><strong>${esc(g.title)}</strong><span>${esc(g.blurb)}</span></span></a>`;

  function viewHome() {
    return `<div class="sb-view">
      <header class="v2-hero">
        <div class="sb-dots" aria-hidden="true"></div><div class="sb-glow glow-main" aria-hidden="true"></div>
        <div class="sb-wrap v2-hero-in">
          <div>
            <h1>Your Discord server, <span class="sb-grad">looked after</span>.</h1>
            <p class="sub">SuperBot greets new people, stops spam, answers tickets and gives your members games to play. One bot, set up with buttons.</p>
            <div class="cta-row">
              <a href="${esc(ADD_URL)}" class="sb-btn sb-btn-primary sb-btn-lg" rel="noopener">Add to Discord ${icon("arrow", "currentColor", 16)}</a>
              <a href="#/start" class="sb-btn sb-btn-ghost sb-btn-lg">How it works</a>
            </div>
            <p class="hint">Free. You choose what is on.</p>
          </div>
          ${previewChat("welcome")}
        </div>
      </header>
      <section class="sb-section"><div class="sb-wrap">
        <div class="sb-sec-head"><div><h2>What it takes off your hands</h2></div><a class="sb-more" href="#/features">Everything it does →</a></div>
        <div class="sb-grid-3">${GUIDE.problems.map((p) => `<a class="sb-card sb-card-hover v2-problem" href="#/do/${esc(p.goal)}"><span class="emoji" aria-hidden="true">${p.emoji}</span><h3>${esc(p.problem)}</h3><p>${esc(p.answer)}</p></a>`).join("")}</div>
      </div></section>
      <section class="sb-section"><div class="sb-wrap v2-split">
        <div class="sb-card"><h2>New here?</h2><p>Add the bot and type <code>/setup</code> for a private review. You can keep your existing channels and roles.</p><a class="sb-btn sb-btn-soft" href="#/start">Get started in three steps</a></div>
        <div class="sb-card"><h2>Already have SuperBot?</h2><p>Change settings, switch features on or off, and see what still needs your attention.</p><a class="sb-btn sb-btn-soft" href="#/manage">Manage my server</a></div>
      </div></section>
      ${footer}
    </div>`;
  }

  /* ── get started ─────────────────────────────────────────── */
  function viewStart() {
    const step = (n, title, body) => `<li class="sb-card"><span class="n" aria-hidden="true">${n}</span><div><h2>${title}</h2>${body}</div></li>`;
    return `<div class="sb-view"><section class="sb-section sb-section-top"><div class="sb-wrap-narrow">
      ${pageHero("", "Get started", "You need a Discord server where you may add bots. It takes a few minutes.")}
      <ol class="v2-steps">
        ${step(1, "Add SuperBot", `<p>Choose your server. Leave <strong>Administrator</strong> unchecked. For a setup invitation, give SuperBot View Channel and Send Messages in one text channel. Add Embed Links there for cards.</p><a class="sb-btn sb-btn-primary" href="${esc(ADD_URL)}" rel="noopener">Add to Discord</a>`)}
        ${step(2, "Open <code>/setup</code> in your server", "<p>The server owner can start here even if no invitation appeared. Choose <strong>Use as is</strong> to keep your settings, or <strong>Use existing only</strong> to skip automatic creation. <strong>Review permissions</strong> explains what each feature needs.</p>")}
        ${step(3, "Choose what to turn on", "<p>In Essential Setup, Save applies that step. Skip leaves it alone. To continue later, open <code>/setup</code> and choose <strong>Resume setup</strong> if available. Advanced setup asks you to review prepared changes before applying them.</p>")}
      </ol>
      <div class="sb-panel"><h2>Good to know</h2><ul class="sb-bullets">
        <li>Just here to play? Try <code>/help</code> in a channel where SuperBot can reply. You can set up greetings and private staff logs later.</li>
        <li>Spam filters and AI answers stay off until you switch them on.</li>
        <li>Commands start with an exclamation mark, like <code>!rank</code>. The main menus also work with a slash, like <code>/help</code>.</li>
        <li>AI answers are optional. They can be wrong, and in a busy channel the AI can mix up who said what.</li>
      </ul></div>
      <p><a class="sb-btn sb-btn-ghost" href="#/manage">Already added it? Manage my server</a></p>
    </div></section>${footer}</div>`;
  }

  /* ── manage my server ────────────────────────────────────── */
  function viewManage() {
    const inDiscord = `<div class="sb-panel"><h2>Inside Discord</h2><div class="sb-cmdlist">${["settings", "setup", "help"].map((n) => cmdRow(D.byCommand(n))).join("")}</div></div>`;
    const panel = `<div class="sb-panel"><h2>On this website</h2>
      <p>Sign in with Discord and pick your server. You see what is on, what needs attention, and every setting in plain words. The bot checks that you are an administrator with every change.</p>
      <div class="sb-row"><a class="sb-btn sb-btn-primary" href="${esc(MANAGE_URL)}/admin">Open the control panel</a><a class="sb-btn sb-btn-ghost" href="${esc(MANAGE_URL)}/demo">Look around in a demo server</a></div></div>`;
    return `<div class="sb-view"><section class="sb-section sb-section-top"><div class="sb-wrap-narrow">
      ${pageHero("", "Manage my server", MANAGE_URL ? "Two ways. They change the same settings." : "You manage SuperBot inside Discord. Type one of these in your server.")}
      ${MANAGE_URL ? panel : ""}${inDiscord}
      <p>Is the bot not in your server yet? <a href="#/start">Start here</a>.</p>
    </div></section>${footer}</div>`;
  }

  /* ── features catalogue ──────────────────────────────────── */
  const fstate = { q: "", area: "" };
  function filteredFeatures() {
    const q = fstate.q.toLowerCase();
    return FEATURES.filter((f) => {
      if (fstate.area && f.area !== fstate.area) return false;
      if (!q) return true;
      return `${f.name} ${f.key} ${f.description} ${f.tags.join(" ")} ${f.words || ""}`.toLowerCase().includes(q);
    });
  }
  function featureCount() {
    return `${filteredFeatures().length} of ${FEATURES.length} features`;
  }
  function featureResults() {
    const q = fstate.q.toLowerCase();
    const rows = filteredFeatures();
    if (!rows.length) {
      return `<div class="sb-empty"><span class="ico">${icon("search", "currentColor", 20)}</span><h4>No features match</h4>Try a different search or clear the filter.<div class="act"><button class="sb-btn sb-btn-ghost sb-btn-sm" data-clear-filters>Clear filters</button></div></div>`;
    }
    /* group by area (in AREAS order) when unfiltered; flat grid when filtered */
    if (!fstate.area && !q) {
      return D.AREAS.map((a) => {
        const inArea = rows.filter((f) => f.area === a.id);
        if (!inArea.length) return "";
        return `<div class="v2-group-head"><span class="sb-tile" style="--c:${a.color};width:30px;height:30px;border-radius:8px">${icon(a.icon, undefined, 16)}</span><h2>${esc(cap(a.name))}</h2><span class="n">${inArea.length}</span></div>
          <div class="sb-grid-3">${inArea.map(featCard).join("")}</div>`;
      }).join("");
    }
    return `<div class="sb-grid-3">${rows.map(featCard).join("")}</div>`;
  }
  function viewFeatures() {
    return `<div class="sb-view"><section class="sb-section sb-section-top"><div class="sb-dots" aria-hidden="true"></div><div class="sb-wrap">
      ${crumb([{ label: "Home", href: "#/" }, { label: "What it does" }])}
      ${pageHero("", "What it does", "Start with what you want to do, or look through every feature below.")}
      <div class="v2-goals">${GUIDE.goals.map(goalCard).join("")}</div>
      <h2 class="v2-all">Every feature</h2>
      <div class="v2-cmdbar">
        <div class="sb-search">${icon("search", "var(--sb-ink-4)", 16)}<input data-q placeholder="Search features…" aria-label="Search features" value="${esc(fstate.q)}" /></div>
      </div>
      <div class="sb-filterbar" role="group" aria-label="Filter by area">
        <button class="sb-pill" data-f="" aria-pressed="${fstate.area === ""}">All</button>
        ${D.AREAS.filter((a) => featuresInArea(a.id).length).map((a) => `<button class="sb-pill" data-f="${a.id}" aria-pressed="${fstate.area === a.id}">${esc(cap(a.name))}</button>`).join("")}
      </div>
      <span class="v2-count" aria-live="polite" data-count>${esc(featureCount())}</span>
      <div data-results>${featureResults()}</div>
    </div></section>${footer}</div>`;
  }
  function wireFeatures(root) {
    const qel = root.querySelector("[data-q]");
    const res = root.querySelector("[data-results]");
    const countEl = root.querySelector("[data-count]");
    const rewire = () => { res.innerHTML = featureResults(); countEl.textContent = featureCount(); wireClear(root, () => { fstate.q = ""; fstate.area = ""; render(); }); };
    if (qel) qel.addEventListener("input", () => { fstate.q = qel.value; rewire(); });
    root.querySelectorAll("[data-f]").forEach((b) =>
      b.addEventListener("click", () => {
        fstate.area = b.getAttribute("data-f");
        root.querySelectorAll("[data-f]").forEach((x) => x.setAttribute("aria-pressed", String(x === b)));
        rewire();
      }));
    wireClear(root, () => { fstate.q = ""; fstate.area = ""; render(); });
  }
  function wireClear(root, fn) {
    root.querySelectorAll("[data-clear-filters]").forEach((b) => b.addEventListener("click", fn));
  }

  /* ── feature detail ──────────────────────────────────────── */
  function viewFeature(key) {
    const f = byFeature(key);
    if (!f) {
      /* back-compat: v1-style #/feature/<areaId> links land on the area hub */
      if (D.byArea(key) || OLD_AREAS[key]) return viewArea(key);
      return notFound("That feature doesn't exist.");
    }
    const a = D.byArea(f.area);
    const color = a ? a.color : "var(--sb-brand)";
    const game = f.is_game ? D.byGame(f.key) : null;
    const helper = HELPERS.find((h) => h.id === f.key);
    const cmds = D.COMMANDS.filter((c) => c.feature === f.key);
    const news = D.CHANGELOG.filter((n) => n.features.includes(f.key)).slice(0, 3);
    const main = cmds.filter((c) => guided.has(c.name));
    const list = main.concat(cmds.filter((c) => !guided.has(c.name)));
    return `<div class="sb-view"><section class="sb-section"><div class="sb-wrap-narrow">
      ${crumb([{ label: "Home", href: "#/" }, { label: "What it does", href: "#/features" }, { label: f.name }])}
      <div class="sb-card sb-detail-head" style="--c:${color}">
        <div class="sb-glow glow" aria-hidden="true"></div>
        <div class="row"><span class="sb-tile sb-tile-lg"><span class="emoji" style="font-size:26px" aria-hidden="true">${esc(f.emoji || "✨")}</span></span><h1>${esc(f.name)}</h1>${trialBadge(f)}</div>
        <p class="tagline">${esc(f.description)}</p>
      </div>
      ${trialPanel(f)}
      ${(f.parts || []).length ? `<div class="sb-panel"><h2>Still a trial</h2><ul class="sb-bullets">${f.parts.map((x) => `<li>${esc(x)}</li>`).join("")}</ul></div>` : ""}
      ${game ? `<div class="sb-panel"><h2>How to play</h2><ol class="sb-bullets">${game.howTo.map((x) => `<li>${esc(x)}</li>`).join("")}</ol></div>` : ""}
      ${helper ? `<div class="sb-panel"><h2>How it works</h2><ol class="sb-bullets">${helper.how_to.map((x) => `<li>${esc(x)}</li>`).join("")}</ol></div>` : ""}
      ${news.length ? `<div class="sb-panel"><h2>Latest news</h2><ul class="sb-bullets">${news.map((n) => `<li>${esc(n.date)}: ${esc(n.title)}</li>`).join("")}</ul><p><a href="#/changelog">All news →</a></p></div>` : ""}
      ${list.length ? `<div class="sb-panel"><h2>Commands</h2><div class="sb-cmdlist">${list.map(cmdRow).join("")}</div></div>` : ""}
      ${MANAGE_URL ? `<p><a class="sb-btn sb-btn-ghost sb-btn-sm" href="${esc(MANAGE_URL)}${demoOf(f)}">See its settings in the demo server</a></p>` : ""}
      ${suggestCta("feature:" + f.key)}
    </div></section>${footer}</div>`;
  }

  /* ── area hub ────────────────────────────────────────────── */
  function viewArea(id) {
    id = OLD_AREAS[id] || id;
    const a = D.byArea(id);
    if (!a) return notFound("That area doesn't exist.");
    const cmds = D.commandsInArea(id);
    const feats = featuresInArea(id);
    return `<div class="sb-view"><section class="sb-section"><div class="sb-wrap-narrow">
      ${crumb([{ label: "Home", href: "#/" }, { label: "What it does", href: "#/features" }, { label: a.name }])}
      <div class="sb-card sb-detail-head" style="--c:${a.color}">
        <div class="sb-glow glow" aria-hidden="true"></div>
        <div class="row"><span class="sb-tile sb-tile-lg">${icon(a.icon)}</span><h1 style="text-transform:capitalize">${esc(a.name)}</h1></div>
        <p class="tagline">${esc(a.description)}</p>
      </div>
      ${feats.length ? `<div class="sb-panel"><h2>Features</h2><div class="sb-grid-2">${feats.map(featCard).join("")}</div></div>` : ""}
      <div class="sb-panel"><h2>Commands</h2><div class="sb-cmdlist">${cmds.map(cmdRow).join("")}</div></div>
      ${suggestCta("area:" + a.id)}
    </div></section>${footer}</div>`;
  }

  /* ── finding a command in everyday words ─────────────────── */
  const STOP = new Set("a an and are as at be bot by can do does for from get how i in is it its let make me my of on or our people should so some someone something that the their them they this to use want when with you your who what where turn give".split(" "));
  const SAME = { ad: "ads", adverts: "ads", commercial: "ads", delete: "remove", erase: "remove", say: "hello", silence: "mute", cash: "coins", points: "xp", quiz: "trivia", raffle: "giveaway", colour: "color", newbie: "new", newbies: "new", member: "members", person: "members", mods: "staff" };
  const stem = (w) => (w.length > 4 ? w.replace(/(ing|ers|er|es|s)$/, "") : w);
  const wordsOf = (t) => String(t).toLowerCase().split(/[^a-z0-9+-]+/).filter(Boolean);
  const INDEX = D.COMMANDS.map((c) => {
    const g = guided.get(c.name);
    return {
      c, g,
      names: [c.name.toLowerCase()].concat(c.aliases.map((a) => a.toLowerCase())),
      strong: new Set(wordsOf(`${c.name} ${c.aliases.join(" ")} ${g ? g.words || "" : ""}`).map(stem)),
      weak: new Set(wordsOf(`${c.summary} ${c.words || ""} ${g ? `${g.does} ${g.goal.title}` : ""}`).map(stem)),
    };
  });
  function findCommands(q) {
    const plain = q.toLowerCase().trim().replace(/^[!/]/, "");
    let words = wordsOf(plain).filter((w) => !STOP.has(w));
    if (!words.length) words = wordsOf(plain);
    const hits = [];
    for (const x of INDEX) {
      let score = x.names.includes(plain) ? 100 : x.names.some((n) => n.startsWith(plain)) ? 40 : 0;
      let found = 0;
      for (const w of words) {
        const tries = [stem(w)].concat(SAME[w] ? [stem(SAME[w])] : []);
        const inSet = (set) => tries.some((t) => set.has(t) || (t.length > 2 && [...set].some((s2) => s2.startsWith(t))));
        if (inSet(x.strong)) { score += tries.some((t) => x.strong.has(t)) ? 7 : 6; found += 1; } else if (inSet(x.weak)) { score += 2; found += 1; }
      }
      if (score) hits.push({ c: x.c, score: score + (x.g ? 3 : 0), all: found === words.length || score >= 40 });
    }
    const best = hits.some((h) => h.all) ? hits.filter((h) => h.all) : hits;
    return best.sort((a, b) => b.score - a.score).map((h) => h.c);
  }

  /* ── commands: by what you want to do ────────────────────── */
  const cstate = { q: "", goal: "" };
  function commandView() {
    if (cstate.q.trim()) {
      const rows = findCommands(cstate.q);
      return { n: rows.length, html: rows.length ? `<div class="sb-cmdlist">${rows.slice(0, 30).map(cmdRow).join("")}</div>`
        : `<div class="sb-empty"><span class="ico">${icon("search", "currentColor", 20)}</span><h2>Nothing found</h2>Try other words, like “spam” or “welcome”. In Discord, <code>!help</code> understands your own words too.<div class="act"><button class="sb-btn sb-btn-ghost sb-btn-sm" data-clear-filters>Show everything</button></div></div>` };
    }
    if (cstate.goal === "all") return { n: D.COMMANDS.length, html: `<div class="sb-cmdlist">${D.COMMANDS.map(cmdRow).join("")}</div>` };
    const goals = cstate.goal ? [byGoal(cstate.goal)] : GUIDE.goals;
    return {
      n: goals.reduce((n, g) => n + g.commands.length, 0),
      html: goals.map((g) => `<div class="v2-group-head"><span class="emoji" aria-hidden="true">${g.emoji}</span><h2>${esc(g.title)}</h2></div><div class="sb-cmdlist">${g.commands.map((c) => cmdRow(D.byCommand(c.command))).join("")}</div>`).join(""),
    };
  }
  const commandCount = (n) => `${n} of ${D.COMMANDS.length} commands`;
  function viewCommands() {
    const v = commandView();
    return `<div class="sb-view"><section class="sb-section sb-section-top"><div class="sb-wrap">
      ${pageHero("", "Commands", "Say what you want to do. You do not need to know what it is called.")}
      <div class="sb-search v2-bigsearch">${icon("search", "var(--sb-ink-4)", 18)}<input type="search" data-q placeholder="For example: block a word" aria-label="Search commands" value="${esc(cstate.q)}" /></div>
      <div class="sb-filterbar" role="group" aria-label="What do you want to do?">
        <button class="sb-pill" data-f="" aria-pressed="${cstate.goal === ""}">Most used</button>
        ${GUIDE.goals.map((g) => `<button class="sb-pill" data-f="${esc(g.id)}" aria-pressed="${cstate.goal === g.id}">${g.emoji} ${esc(g.title)}</button>`).join("")}
        <button class="sb-pill" data-f="all" aria-pressed="${cstate.goal === "all"}">Everything</button>
      </div>
      <span class="v2-count" aria-live="polite" data-count>${esc(commandCount(v.n))}</span>
      <div data-results>${v.html}</div>
    </div></section>${footer}</div>`;
  }
  function wireCommands(root) {
    const res = root.querySelector("[data-results]");
    const countEl = root.querySelector("[data-count]");
    const qel = root.querySelector("[data-q]");
    const clearAll = () => { cstate.q = ""; cstate.goal = ""; render(); };
    /* the live region persists across re-renders: only its TEXT changes, so
       screen readers actually announce each result */
    const rewire = () => { const v = commandView(); res.innerHTML = v.html; countEl.textContent = commandCount(v.n); wireClear(root, clearAll); };
    qel.addEventListener("input", () => { cstate.q = qel.value; rewire(); });
    root.querySelectorAll("[data-f]").forEach((b) =>
      b.addEventListener("click", () => {
        cstate.goal = b.getAttribute("data-f");
        cstate.q = qel.value = "";
        root.querySelectorAll("[data-f]").forEach((x) => x.setAttribute("aria-pressed", String(x === b)));
        rewire();
      }));
    wireClear(root, clearAll);
  }

  /* ── one job ─────────────────────────────────────────────── */
  function viewGoal(id) {
    const g = byGoal(id);
    if (!g) return notFound();
    const scene = g.commands.map((c) => c.scene).find(Boolean);
    return `<div class="sb-view"><section class="sb-section"><div class="sb-wrap-narrow">
      ${crumb([{ label: "Home", href: "#/" }, { label: "What it does", href: "#/features" }, { label: g.title }])}
      ${pageHero("", `<span aria-hidden="true">${g.emoji}</span> ${esc(g.title)}`, g.blurb)}
      ${scene ? sceneBox(scene) : ""}
      <div class="sb-cmdlist">${g.commands.map((c) => cmdRow(D.byCommand(c.command))).join("")}</div>
      <p class="v2-next"><a class="sb-btn sb-btn-primary" href="${esc(ADD_URL)}" rel="noopener">Add to Discord</a> <a class="sb-btn sb-btn-ghost" href="#/manage">Manage my server</a></p>
    </div></section>${footer}</div>`;
  }
  const sceneBox = (scene) => previewChat(scene).replace(/<div class="v2-chat-pick"[\s\S]*?<\/div>/, "");

  /* ── command detail ──────────────────────────────────────── */
  function viewCommand(name) {
    const c = D.byCommand(name);
    if (!c) return notFound("That command doesn't exist.");
    const g = guided.get(c.name);
    const example = g ? g.example : c.examples[0];
    const related = g ? g.goal.commands.filter((x) => x.command !== c.name).slice(0, 5).map((x) => D.byCommand(x.command))
      : D.COMMANDS.filter((x) => x.feature === c.feature && x.name !== c.name).slice(0, 5);
    const panel = (title, body) => `<div class="sb-panel"><h2>${title}</h2>${body}</div>`;
    return `<div class="sb-view"><section class="sb-section"><div class="sb-wrap-narrow">
      ${crumb([{ label: "Home", href: "#/" }, { label: "Commands", href: "#/commands" }, { label: typed(c) }])}
      <div class="sb-card sb-detail-head">
        <h1 class="sb-cmd-name">${esc(typed(c))}</h1>
        <p class="tagline">${esc(g ? g.does : c.summary)}</p>
      </div>
      ${example ? panel("Example", `<div class="sb-example">${esc(example)}</div>`) : ""}
      ${g && g.see ? panel("What happens", `<p>${esc(g.see)}</p>`) : ""}
      ${g && g.scene ? sceneBox(g.scene) : ""}
      <div class="sb-panel"><dl class="v2-facts">
        <div><dt>Who can use it</dt><dd>${esc(who(c))}</dd></div>
        ${c.usage !== typed(c) ? `<div><dt>Full form</dt><dd><code>${esc(c.usage)}</code></dd></div>` : ""}
        ${c.aliases.length ? `<div><dt>Also works as</dt><dd>${c.aliases.slice(0, 4).map((a) => `<code>!${esc(a)}</code>`).join(" ")}</dd></div>` : ""}
      </dl></div>
      ${related.length ? panel("Goes well with", `<div class="sb-cmdlist">${related.map(cmdRow).join("")}</div>`) : ""}
      ${suggestCta("command:" + c.name)}
    </div></section>${footer}</div>`;
  }

  /* ── games ───────────────────────────────────────────────── */
  function viewGames() {
    return `<div class="sb-view"><section class="sb-section sb-section-top"><div class="sb-dots" aria-hidden="true"></div><div class="sb-wrap">
      ${crumb([{ label: "Home", href: "#/" }, { label: "Games" }])}
      ${pageHero("", "Games", "Played right in the chat, alone or against each other.")}
      <div class="v2-try">${previewChat("blackjack", ["blackjack", "fish"])}</div>
      <div class="sb-grid-3">${D.GAMES.map(gameCard).join("")}</div>
      ${HELPERS.length ? `<div class="v2-group-head"><h2>Help with other games</h2></div>
      <p class="sb-lead">You play these outside Discord. SuperBot knows a lot about them.</p>
      <div class="sb-grid-3">${HELPERS.map(helperCard).join("")}</div>` : ""}
    </div></section>${footer}</div>`;
  }

  function viewGame(id) {
    const g = D.byGame(id);
    /* helpers and the games menu used to live here: old links keep working */
    if (!g) return byFeature(id) ? viewFeature(id) : notFound("That game doesn't exist.");
    const c = D.byCommand(g.command);
    const f = byFeature(g.id);
    return `<div class="sb-view"><section class="sb-section"><div class="sb-wrap-narrow">
      ${crumb([{ label: "Home", href: "#/" }, { label: "Games", href: "#/games" }, { label: g.name }])}
      <div class="sb-card sb-detail-head" style="--c:${g.color}">
        <div class="sb-glow glow" aria-hidden="true"></div>
        <div class="row"><span class="sb-tile sb-tile-lg">${f && f.emoji ? `<span class="emoji" style="font-size:26px" aria-hidden="true">${esc(f.emoji)}</span>` : icon(g.icon)}</span><h1>${esc(g.name)}</h1>${trialBadge(f || {})}</div>
        <p class="tagline">${esc(g.description)}</p>
      </div>
      ${trialPanel(f || {})}
      <div class="sb-panel"><h2>How to play</h2><ol class="sb-bullets">${g.howTo.map((s2) => `<li>${esc(s2)}</li>`).join("")}</ol></div>
      <div class="sb-panel"><h2>Command</h2><div class="sb-cmdlist">${cmdRow(c)}</div></div>
      ${suggestCta("game:" + g.id)}
    </div></section>${footer}</div>`;
  }

  /* ── changelog ───────────────────────────────────────────── */
  const lstate = { kind: "", where: "" };
  const inPlace = (rel, where) => !where || rel.where.includes(where);
  const newsLinks = (rel) => rel.features.map(byFeature).filter(Boolean)
    .map((f) => `<a href="#/feature/${encodeURIComponent(f.key)}">${esc(f.emoji)} ${esc(f.name)}</a>${trialBadge(f)}`).join(" ");
  const newsItem = (rel) => `
      <div class="sb-rel">
        <div class="sb-rel-aside">
          <span class="when">${esc(rel.date)}</span>
        </div>
        <div class="sb-rel-body">
          <span class="sb-rel-node" aria-hidden="true"></span>
          <h2>${esc(rel.title)}</h2>
          <p class="v2-news-marks">${rel.staff ? '<span class="sb-badge sb-badge-info">For staff</span>' : ""}${rel.where.map((w) => `<span class="sb-badge sb-badge-neutral">${w === "bot" ? "Bot" : "Website"}</span>`).join("")}</p>
          <ul class="sb-changes">${rel.changes.map((c) => `<li class="sb-ch sb-ch-${c.type}"><span class="sb-ch-tag">${c.type}</span><span>${esc(c.text)}</span></li>`).join("")}</ul>
          ${rel.points.length ? `<ul class="sb-bullets">${rel.points.map((x) => `<li>${esc(x)}</li>`).join("")}</ul>` : ""}
          ${rel.features.length ? `<p class="v2-news-links">${newsLinks(rel)}</p>` : ""}
        </div>
      </div>`;
  function changelogEntries() {
    const rels = D.CHANGELOG
      .filter((rel) => inPlace(rel, lstate.where) && (!lstate.kind || rel.changes.some((c) => c.type === lstate.kind)));
    /* no per-release build link: the data layer only carries the CURRENT
       deploy's commit, and stamping it on every historical release would be
       false provenance */
    const none = `<div class="sb-empty"><span class="ico">${icon("doc", "currentColor", 20)}</span><h4>No news of this kind yet</h4><div class="act"><button class="sb-btn sb-btn-ghost sb-btn-sm" data-clear-filters>Show everything</button></div></div>`;
    /* before December 2026 the news did not say whether it was about the bot or the site */
    const older = lstate.where ? `<p class="v2-news-older">News from before December 2026 does not say this. Choose Everything to read it.</p>` : "";
    return (rels.length ? `<div class="sb-timeline">${rels.map(newsItem).join("")}</div>` : none) + older;
  }
  function viewChangelog() {
    const kinds = ["added", "improved", "fixed", "removed"]
      .filter((k) => D.CHANGELOG.some((rel) => rel.changes.some((c) => c.type === k)));
    const pill = (group, value, label) => `<button class="sb-pill" data-${group}="${value}" aria-pressed="${lstate[group] === value}">${label}</button>`;
    return `<div class="sb-view"><section class="sb-section sb-section-top"><div class="sb-dots" aria-hidden="true"></div><div class="sb-wrap-narrow">
      ${crumb([{ label: "Home", href: "#/" }, { label: "What's new" }])}
      ${pageHero("", "What's new", "The bot and the website in one list, newest first.")}
      <div class="sb-filterbar" role="group" aria-label="Bot or website">
        ${pill("where", "", "Everything")}${pill("where", "bot", "Bot")}${pill("where", "website", "Website")}
      </div>
      <div class="sb-filterbar" role="group" aria-label="Kind of change">
        ${pill("kind", "", "All")}${kinds.map((k) => pill("kind", k, cap(k))).join("")}
      </div>
      <div data-results>${changelogEntries()}</div>
    </div></section>${footer}</div>`;
  }
  function wireChangelog(root) {
    const res = root.querySelector("[data-results]");
    const clearAll = () => { lstate.kind = ""; lstate.where = ""; render(); };
    ["where", "kind"].forEach((group) => {
      const pills = root.querySelectorAll(`button[data-${group}]`);
      pills.forEach((b) =>
        b.addEventListener("click", () => {
          lstate[group] = b.getAttribute(`data-${group}`);
          pills.forEach((x) => x.setAttribute("aria-pressed", String(x === b)));
          res.innerHTML = changelogEntries();
          wireClear(root, clearAll);
        }));
    });
    wireClear(root, clearAll);
  }

  /* ── is it online? ───────────────────────────────────────── */
  /* This site is not connected to the bot, so it must not claim a state. */
  function viewStatus() {
    return `<div class="sb-view"><section class="sb-section sb-section-top"><div class="sb-wrap-narrow">
      ${pageHero("", "Is it online?", "This website cannot see that. Your server can.")}
      <ol class="v2-steps">
        <li class="sb-card"><span class="n" aria-hidden="true">1</span><div><h2>Look at the member list</h2><p>A green dot next to SuperBot means it is running.</p></div></li>
        <li class="sb-card"><span class="n" aria-hidden="true">2</span><div><h2>Type <code>!ping</code></h2><p>It answers with how fast it reacts. No answer in one channel only? Then commands may be switched off there.</p></div></li>
        <li class="sb-card"><span class="n" aria-hidden="true">3</span><div><h2>Wait a minute</h2><p>After an update the bot restarts, and is away for a moment.</p></div></li>
      </ol>
      ${suggestCta("status")}
    </div></section>${footer}</div>`;
  }

  /* ── palette registration ────────────────────────────────── */
  function registerPalette() {
    const items = [];
    [["Home", "#/"], ["What it does", "#/features"], ["Commands", "#/commands"], ["Games", "#/games"], ["Get started", "#/start"],
     ["Manage my server", "#/manage"], ["What's new", "#/changelog"], ["Is it online?", "#/status"], ["Report a problem", "/submit"]]
      .forEach(([label, href]) => items.push({ group: "Pages", label, href, sub: "page" }));
    GUIDE.goals.forEach((g) => items.push({ group: "I want to", label: g.title, sub: "", href: "#/do/" + g.id, keywords: g.commands.map((c) => c.words || "").join(" ") }));
    FEATURES.forEach((f) => items.push({ group: "Features", label: f.name, sub: f.area, href: "#/feature/" + encodeURIComponent(f.key), keywords: `${f.tags.join(" ")} ${f.words || ""}` }));
    D.GAMES.forEach((g) => items.push({ group: "Games", label: g.name, sub: "!" + g.command, href: "#/game/" + encodeURIComponent(g.id) }));
    D.COMMANDS.forEach((c) => items.push({ group: "Commands", code: typed(c), label: clip((guided.get(c.name) || {}).does || c.summary, 60), sub: "", href: "#/command/" + encodeURIComponent(c.name), keywords: `${c.aliases.join(" ")} ${(guided.get(c.name) || {}).words || ""}` }));
    S.palette.register(items);
  }

  /* ── nav chrome (install links) ──────────────────────────── */
  function initNavChrome() {
    document.querySelectorAll("[data-add-url]").forEach((el) => { el.href = ADD_URL; el.setAttribute("rel", "noopener"); });
  }

  /* ── router ──────────────────────────────────────────────── */
  const TITLES = {
    home: document.title,
    features: "What it does — SuperBot", commands: "Commands — SuperBot", games: "Games — SuperBot",
    start: "Get started — SuperBot", manage: "Manage my server — SuperBot",
    changelog: "What's new — SuperBot", status: "Is it online? — SuperBot",
  };
  function safeDecode(s) {
    /* decodeURIComponent throws on malformed escapes ("100%", "%zz") — and
       chat apps routinely truncate trailing %XX in shared links. Degrade to
       the raw segment; the not-found views handle an unknown entity. */
    try { return decodeURIComponent(s); } catch (e) { return s; }
  }
  function parse() {
    const h = (location.hash || "#/").replace(/^#/, "");
    const seg = h.split("/").filter(Boolean);
    return { name: seg[0] || "home", param: seg[1] ? safeDecode(seg[1]) : null };
  }
  function setNav(name) {
    document.querySelectorAll("[data-nav]").forEach((a) => {
      if (a.getAttribute("data-nav") === name) a.setAttribute("aria-current", "page");
      else a.removeAttribute("aria-current");
    });
  }
  let firstRender = true;
  function render() {
    const r = parse();
    let html, navKey = r.name, title = TITLES[r.name];
    switch (r.name) {
      case "home": html = viewHome(); break;
      case "features": html = viewFeatures(); break;
      case "feature": html = viewFeature(r.param); navKey = "features";
        title = (byFeature(r.param) || {}).name ? `${byFeature(r.param).name} — SuperBot` : title; break;
      case "area": html = viewArea(r.param); navKey = "features";
        title = D.byArea(r.param) ? `${D.byArea(r.param).name} — SuperBot` : title; break;
      case "do": html = viewGoal(r.param); navKey = "features";
        title = byGoal(r.param) ? `${byGoal(r.param).title} — SuperBot` : title; break;
      case "start": html = viewStart(); break;
      case "manage": html = viewManage(); break;
      case "commands": html = viewCommands(); break;
      case "command": html = viewCommand(r.param); navKey = "commands";
        title = D.byCommand(r.param) ? `!${r.param} — SuperBot` : title; break;
      case "games": html = viewGames(); break;
      case "game": html = viewGame(r.param); navKey = "games";
        title = D.byGame(r.param) ? `${D.byGame(r.param).name} — SuperBot` : title; break;
      case "changelog": html = viewChangelog(); break;
      case "status": html = viewStatus(); break;
      default: html = notFound(); navKey = "";
    }
    app.innerHTML = html;
    document.title = title || TITLES.home;
    setNav(navKey);
    wireChat(app);
    if (r.name === "commands") wireCommands(app);
    if (r.name === "features") wireFeatures(app);
    if (r.name === "changelog") wireChangelog(app);
    app.querySelectorAll("[data-palette-open]").forEach((b) => b.addEventListener("click", S.palette.open));
    window.scrollTo(0, 0);
    /* a11y: move focus to the page content on SPA navigation (not initial load) */
    if (!firstRender) app.focus({ preventScroll: true });
    firstRender = false;
  }

  window.addEventListener("hashchange", render);
  if (!location.hash) location.replace("#/");
  /* the skip link must move focus, not navigate — "#app" is not a route */
  const skip = document.querySelector(".sb-skip");
  if (skip) skip.addEventListener("click", (e) => { e.preventDefault(); app.focus(); });
  registerPalette();
  initNavChrome();
  S.initChrome();
  render();
})();
