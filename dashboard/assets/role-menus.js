// The page with role menus. `preview` works out what members will see, the way the bot
// draws the real message, so it follows every choice and the demo runs without a server.
// tests/unit/dashboard/test_role_menus_page.py compares the two.
"use strict";

const MOST = 25; // what fits in one menu in Discord

const same = (a, b) => (a.id || b.id ? a.id === b.id : a.name.toLowerCase() === b.name.toLowerCase());

/** The message as members see it: words, lines, footer, and the list or buttons. */
const preview = (data, draft) => {
  const theme = data.themes.find((t) => t.key === draft.theme) || data.themes[0];
  const inServer = (role) => data.roles.find((r) => r.id === role.id);
  // A role that somebody deleted in Discord is not in the message any more.
  const lines = draft.roles.filter((r) => !r.id || inServer(r)).map((role) => {
    const real = inServer(role);
    return { emoji: role.emoji, name: real ? real.name : role.name, color: real ? real.color : role.color, count: real ? real.members : 0 };
  });
  // A new rule cannot tell us whether current holders overlap.
  const held = lines.filter((line) => line.count);
  const most = Number(draft.rule) || 0;
  let foot = "";
  if (draft.rule === "one") foot = "Pick one — choosing another swaps it.";
  else if (draft.rule === "keep") foot = "Tap to claim — this menu only ever adds a role.";
  else if (draft.style !== "button") {
    foot = "Select every role you want to keep. Unselected roles on this menu are removed.";
    if (most) foot += ` Choose up to ${most}.`;
  } else if (most) foot = `You can hold up to ${most} of these roles.`;
  foot = foot || theme.footer || "Pick the roles you want.";
  return {
    color: theme.color,
    title: draft.hide_title ? null : draft.title || "Pick your roles",
    words: draft.description,
    lines,
    foot,
    counts: draft.show_counts,
    total: held.length > 1 ? null : held[0]?.count ?? 0,
    buttons: draft.style === "button",
    closed: draft.rule === "one" ? "Pick one…" : "Select all roles you want to keep…",
  };
};

// Compare with the last acknowledged post, never with a newly fetched server version.
const hasChanges = (draft, baseline, channel, pending) =>
  Boolean(channel || pending || JSON.stringify(draft) !== JSON.stringify(baseline));

// Identify the text chat attached to a voice channel without implying a call.
const destination = (name, kind) => {
  if (kind === "thread") return { label: `Thread · ${name}`, hint: "" };
  if (kind === "voice") return { label: `Voice chat · ${name}`, hint: "In Discord, use Show Chat to open the messages without joining the call." };
  if (kind === "stage") return { label: `Stage chat · ${name}`, hint: "" };
  return { label: `#${name}`, hint: "" };
};

// Include category in the confirmation as well as the picker. Even category
// names can repeat, so keep the channel ID for otherwise identical labels.
const placeFor = (channel, channels) => {
  if (!channel.name) return { label: "Channel unavailable", hint: "" };
  const place = destination(channel.name, channel.chat_kind);
  const category = channel.category || "";
  const ambiguous = channels.some(c => c.id !== channel.id &&
    (c.category || "") === category && c.chat_kind === channel.chat_kind &&
    c.name.toLowerCase() === channel.name.toLowerCase());
  if (category) place.label += ` · ${category}`;
  if (ambiguous || channel.chat_kind === "thread") place.label += ` · ${channel.id}`;
  return place;
};

// Use the full server list even when the other role is already selected.
const roleLabels = (roles) => {
  const seen = new Set(), repeated = new Set();
  for (const role of roles) {
    const key = role.name.toLowerCase();
    if (seen.has(key)) repeated.add(key);
    seen.add(key);
  }
  return role => role.id && repeated.has(role.name.toLowerCase())
    ? `${role.name} · ID ${role.id}` : role.name;
};

// A group shortcut only names a role. Never remove two distinct selections.
const groupChoice = (roles, choice) => {
  const matches = roles.filter(role => role.name.toLowerCase() === choice.name.toLowerCase());
  return { selected: matches.length > 0, removable: matches.length === 1 ? matches[0] : null };
};

// Advisory only. A draft can have old names or unbound suggestions. Never
// attribute permissions by name, or hide a warning because a role is refused.
const staffWarnings = (choices, roles) => {
  const selected = new Set(choices.map(choice => choice.id).filter(Boolean));
  return roles.filter(role => role.power && selected.has(role.id))
    .map(role => `${role.name} (ID ${role.id}) ${role.power}.`);
};

// Permission bitsets and snowflakes must survive a JSON round trip exactly.
const staffApproval = role => {
  if (!role?.power || role.refused || typeof role.id !== "string" ||
      typeof role.permissions !== "string" || !/^\d+$/.test(role.permissions)) return null;
  const {id, name, permissions, power} = role;
  return {id, name, permissions, power};
};

const currentApprovals = (allowed, chosen, roles) => allowed.filter(approval => {
  if (!chosen.some(role => role.id === approval.id)) return false;
  const live = staffApproval(roles.find(role => role.id === approval.id));
  return live && live.name === approval.name && live.permissions === approval.permissions &&
    live.power === approval.power;
});

// Server questions concern existing selections. Local additions are still pending.
const pendingReviews = (asking, chosen) => asking.filter(role =>
  !role.reviewSelected || chosen.some(item => item.id === role.id));

// Keep object identity: template suggestions are tracked by reference.
const recoverRoles = (roles, assigned = {}) => {
  for (const role of roles) {
    if (role.id) continue;
    if (Object.hasOwn(assigned, role.name)) role.id = assigned[role.name];
  }
};

// Retain the list the editor opened, even if a failed POST returns fresh state.
const createFields = (menus, channel) => ({
  channel_id: channel,
  seen_menus: JSON.stringify(menus.filter(m => m.channel_id === channel).map(m => m.id)),
});

const savedMessage = (answer) => answer.ok && answer.reached === false
  ? `${answer.message} Check the channel first. If the post is still there, restore my access and save again. Use “Post it again” only if the original is gone.`
  : answer.message;

if (typeof module !== "undefined") module.exports = { savedMessage, staffWarnings, pendingReviews, staffApproval, currentApprovals, createFields, preview, same, hasChanges, destination, placeFor, recoverRoles, roleLabels, groupChoice };

if (typeof document !== "undefined") (() => {
  const root = document.getElementById("role-menus");
  const $ = (id) => document.getElementById(id);
  const demo = "demo" in root.dataset;
  let data = JSON.parse($("role-menus-data").textContent);

  const empty = () => ({ title: "Pick your roles", description: "", style: "dropdown", rule: "any", theme: data.themes[0].key, card_template: "", card_text: "", hide_title: false, hide_banner_title: false, show_counts: false, roles: [] });
  let draft = empty();
  let ready = null; // the ready-made menu that was chosen, "" for an empty one
  let original = null;
  let originalRevision = "";
  let menu = ""; // the menu that is being changed; empty for a new one
  let channel = "";
  let openedMenus = data.menus;
  let allowed = []; // staff roles somebody said yes to
  let asking = []; // staff roles that wait for that yes
  let group = "";
  let removing = ""; // the menu that waits for "Delete"
  let busy = false;
  let said = null; // { ok, text, url }
  let lookOpen = true;
  // Track only the original suggestions so clearing them preserves manual additions.
  let suggestions = new Set();

  const card = "rounded-xl border border-slate-800 bg-slate-900/70";
  const quiet = "rounded-lg border border-slate-700 px-4 py-2.5 text-sm font-medium hover:border-sky-600";
  const small = "rounded-lg border border-slate-700 px-3 py-2 text-sm font-medium hover:border-sky-600";
  const field = "rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm";
  const green = "rounded-lg bg-sky-600 px-4 py-2.5 text-sm font-semibold hover:bg-sky-500";
  const h = (tag, props = {}, ...inner) => {
    const el = document.createElement(tag);
    for (const [k, v] of Object.entries(props)) {
      if (v === null || v === undefined || v === false) continue;
      if (k.startsWith("on") && typeof v === "function") el.addEventListener(k.slice(2), v);
      else if (k === "class") el.className = v;
      else if (k === "color") el.style.color = v;
      else el.setAttribute(k, v === true ? "" : v);
    }
    el.append(...inner.flat(Infinity).filter((x) => x !== null && x !== undefined && x !== false));
    return el;
  };
  const button = (key, text, press, props = {}) => h("button", { type: "button", class: quiet, "data-key": key, disabled: busy, onclick: press, ...props }, text);
  const pick = (key, text, on, press, props = {}) => button(key, text, press, { class: `pick ${quiet}`, "aria-pressed": String(on), ...props });
  const step = (title, ...inner) => h("section", { class: `${card} p-4` }, h("h3", { class: "mb-3 text-lg font-semibold" }, title), ...inner);
  const row = (...inner) => h("div", { class: "flex flex-wrap gap-2" }, ...inner);
  const note = (text) => text && h("p", { class: "mt-2 text-sm text-slate-400" }, text);
  const many = (n, word) => `${n} ${word}${n === 1 ? "" : "s"}`;
  const inServer = (role) => data.roles.find((r) => r.id === role.id);

  const showStaff = choices => {
    const warnings = staffWarnings(choices, data.roles);
    if (!warnings.length) return null;
    return h("span", { class: "block mt-2 text-sm text-amber-200" },
      h("strong", {}, "⚠️ Staff permissions at last refresh"),
      warnings.map(text => h("span", { class: "block" }, text)),
      "Published choices stay active. Check role permissions and who has each role in Discord.");
  };

  /* ── the preview ─────────────────────────────────────────── */
  /** Discord's own marks for bold, underlined, slanted, struck and code. */
  const marked = (text) => {
    const found = /(\*\*|__|~~|`|\*|_)(?=\S)([\s\S]*?\S)\1/.exec(text);
    if (!found) return [text];
    const tag = { "**": "strong", "__": "u", "~~": "s", "`": "code", "*": "em", _: "em" }[found[1]];
    return [text.slice(0, found.index), h(tag, {}, tag === "code" ? found[2] : marked(found[2])), ...marked(text.slice(found.index + found[0].length))];
  };
  /** A server's own emoji has a code; Discord shows its picture. */
  const emojiOf = (text) => {
    const own = /^<(a?):(\w+):(\d+)>$/.exec(text || "");
    return own ? h("img", { src: `https://cdn.discordapp.com/emojis/${own[3]}.${own[1] ? "gif" : "webp"}?size=32`, alt: `:${own[2]}:`, class: "inline h-5 w-5" }) : text || "";
  };
  let bannerTimer = 0;
  let bannerShown = "";
  const drawBanner = () => {
    clearTimeout(bannerTimer);
    const slot = $("banner");
    if (!slot || !draft.card_template || demo) return;
    const wanted = `/admin/${root.dataset.server}/role-menus/banner?${new URLSearchParams({ card: draft.card_template, theme: draft.theme, title: draft.title, text: draft.card_text, hide_banner_title: draft.hide_banner_title ? "1" : "0" })}`;
    if (wanted === bannerShown) {
      slot.src = wanted;
      slot.hidden = false;
      return;
    }
    // Not at every letter: the bot draws this one.
    bannerTimer = setTimeout(() => {
      const next = new Image();
      next.onload = () => {
        if (slot !== $("banner")) return;
        bannerShown = wanted;
        slot.src = wanted;
        slot.hidden = false;
      };
      next.src = wanted;
    }, 500);
  };
  const drawPreview = () => {
    const see = preview(data, draft);
    const total = see.total;
    const lines = see.lines.map((l) => h("div", { class: "line" }, emojiOf(l.emoji), " ", h("span", { class: "role", color: l.color }, `@${l.name}`), see.counts ? ` · 👥 ${l.count}` : ""));
    const box = h("div", { class: "embed" },
      see.title && h("div", { class: "title" }, marked(see.title)),
      see.words && h("div", { class: "words" }, marked(see.words)),
      lines.length ? h("div", {}, h("div", { class: "title" }, "Roles"), lines) : h("div", { class: "line" }, "Add a role, and it shows here."),
      draft.card_template && !demo ? h("img", { id: "banner", alt: `Banner: ${draft.hide_banner_title ? "" : draft.title}. ${draft.card_text}`, hidden: true }) : null,
      h("div", { class: "foot" }, see.foot, see.counts && total !== null ? `  ·  👥 ${total} ${total === 1 ? "person" : "people"} signed up` : ""),
    );
    box.style.borderLeftColor = see.color;
    const control = see.buttons
      ? h("div", { class: "buttons" }, see.lines.map((l) => h("span", {}, emojiOf(l.emoji), " ", l.name)), see.counts && see.lines.length < MOST ? h("span", { class: "who" }, "👥 Who's in?") : null)
      : h("div", {},
        h("details", { class: "list-box" }, h("summary", {}, see.closed, h("span", { "aria-hidden": "true" }, "⌄")), h("ul", {}, see.lines.map((l) => h("li", {}, emojiOf(l.emoji), " ", l.name)))),
        see.counts ? h("div", { class: "buttons" }, h("span", { class: "who" }, "👥 Who's in?")) : null);
    const wasOpen = $("preview").querySelector("details")?.open;
    $("preview").replaceChildren(
      h("h3", { class: "mb-2 text-lg font-semibold" }, "👀 This is what members will see"),
      h("div", { class: "dc" }, h("strong", {}, "SuperBot "), h("span", { class: "app" }, "APP"), box, control),
    );
    if (wasOpen && $("preview").querySelector("details")) $("preview").querySelector("details").open = true;
    drawBanner();
  };

  /** Each warning applies to just the role on this button. */
  const staffQuestion = (label) => {
    const role = asking[0];
    if (!role) return null;
    const real = inServer(role);
    const approval = staffApproval(real);
    const answer = yes => {
      if (busy || asking[0] !== role) return;
      asking.shift();
      if (!yes) {
        draft.roles = draft.roles.filter(r => !same(r, role));
        draw();
      } else if (!approval) {
        said = { ok: false, text: "Reload the page and review the current staff roles." };
        draw();
      } else {
        allowed.push(approval);
        add([role]);
      }
    };
    return h("div", { class: "mb-3 rounded-xl border border-amber-900/60 bg-amber-950/30 px-4 py-3 text-sm text-amber-200", role: "alert" },
      h("p", {}, `⚠️ ${label(real || role)} ${real?.power || "has extra permissions"}.`),
      h("p", { class: "mb-3" }, "Every member could give this role to themselves.",
        asking.length > 1 ? ` Review ${asking.length} roles one at a time.` : ""),
      row(
        button(`staff-no-${role.id}`, "Leave it out", () => answer(false), { class: green }),
        button(`staff-yes-${role.id}`, "Add it anyway", () => answer(true)),
      ));
  };

  /* ── what posting does, and the button for it ────────────── */
  const dirty = () => hasChanges(draft, original || empty(), !menu && channel, asking.length);
  const mayDiscard = () => !dirty() || window.confirm("Discard your unsaved changes? This won’t change any posted menus.");
  window.addEventListener("beforeunload", (event) => {
    if (!busy && !dirty()) return;
    event.preventDefault();
    event.returnValue = true;
  });

  const drawFinish = () => {
    const fresh = draft.roles.filter((r) => !r.id && !data.roles.some((x) => x.name === r.name)).length;
    const places = Map.groupBy ? [...Map.groupBy(data.channels, (c) => c.category)] : [["", data.channels]];
    const here = data.channels.find((c) => c.id === channel);
    const place = here && placeFor(here, data.channels);
    const missing = asking.length ? `Answer the question about ${asking[0].name} first.` : !draft.roles.length ? "Add at least one role first." : !menu && !here ? "Choose a channel first." : !menu && !here.posts ? "Choose a channel the bot can post in." : "";
    const does = [fresh ? `makes ${many(fresh, "new role")}` : "", menu ? "changes the menu where it is" : place && here.posts ? `posts this menu in ${place.label}` : ""].filter(Boolean);
    $("finish").replaceChildren(...[
        !menu && h("label", { class: "mb-3 block text-sm" }, h("span", { class: "mb-1 block font-medium" }, "Post in"),
          h("select", { class: `${field} w-full py-2.5`, "data-key": "channel", onchange: (e) => { channel = e.target.value; said = null; draw(); } },
            h("option", { value: "" }, "Choose a channel…"),
            places.map(([name, list]) => { const all = list.map((c) => h("option", { value: c.id, selected: c.id === channel, disabled: !c.posts }, placeFor(c, data.channels).label + (c.posts ? "" : " (the bot can't post here)"))); return name ? h("optgroup", { label: name }, all) : all; }))),
      !menu && place?.hint && note(place.hint),
      does.length ? h("div", { class: "mb-3 text-sm text-slate-300" }, menu ? "When you save, SuperBot:" : "When you post, SuperBot:", h("ul", { class: "list-disc pl-5" }, does.map((d) => h("li", {}, d)))) : null,
      row(button("post", busy ? "Working…" : menu ? "💾 Save changes" : "🚀 Post menu", post, { class: green, disabled: busy || !!missing }), menu || dirty() ? button("new", menu ? (dirty() ? "Cancel editing" : "Finish editing") : "Discard draft", () => start(empty(), null)) : null),
      missing ? note(missing) : null,
      h("p", { id: "said", role: "status", class: `mt-3 text-sm ${said && !said.ok ? "text-rose-300" : "text-sky-300"}` }, said ? said.text : "", said && said.url ? [" ", h("a", { href: said.url, target: "_blank", rel: "noopener", class: "underline" }, "Go to it")] : null),
    ].filter(Boolean));
  };

  /* ── the menus there are ─────────────────────────────────── */
  const drawMine = () => {
    $("mine").hidden = !data.menus.length;
    $("mine").replaceChildren(row(h("h2", { class: "text-xl font-semibold" }, "Your menus"), button("jump-new", "＋ New menu", () => { if (menu) start(empty(), ""); else { $("doing").focus(); $("doing").scrollIntoView(); } }, { class: green })), h("ul", { class: "space-y-2" }, data.menus.map((m) => {
      const place = placeFor({ name: m.channel, id: m.channel_id, category: m.category, chat_kind: m.chat_kind }, data.channels);
      const where = !m.channel ? place.label : m.url || demo ? `in ${place.label}` : "not posted";
      const rule = { one: "pick one", any: "pick any", keep: "keep for good" }[m.draft.rule] || `up to ${m.draft.rule}`;
      const about = h("span", { class: "min-w-0 flex-1 basis-56" }, h("span", { class: "block font-semibold" }, m.draft.title), h("span", { class: "block text-sm text-slate-300" }, `${many(m.draft.roles.length, "role")} · ${rule} · ${where}`, m.url ? [" · ", h("a", { href: m.url, target: "_blank", rel: "noopener", class: "text-sky-300 underline" }, "Go to it")] : null), m.url && place.hint ? h("span", { class: "block text-sm text-slate-400" }, place.hint) : null);
      const warning = showStaff(m.draft.roles);
      if (warning) about.append(warning);
      const box = `flex flex-wrap items-center gap-3 ${card} px-4 py-3`;
      if (removing === m.id) return h("li", { class: box },
        h("span", { class: "min-w-0 flex-1 basis-56 text-sm" }, h("strong", {}, `Delete “${m.draft.title}”?`), " Its message goes too, and this can't be undone. The roles stay, and members keep them."),
        row(button(`keep-${m.id}`, "Keep it", () => { removing = ""; draw(); }, { class: green }), button(`gone-${m.id}`, "Delete the menu", () => act(m, "delete"), { class: "rounded-lg border border-rose-700 px-4 py-2.5 text-sm font-medium text-rose-200 hover:bg-rose-950" })));
      return h("li", { class: box, "aria-current": menu === m.id ? "true" : null }, about, row(
        button(`change-${m.id}`, "Change", () => start(m.draft, "", m.id), { class: small }),
        button(`copy-${m.id}`, "Copy", () => start({ ...m.draft, title: `${m.draft.title} (copy)`.slice(0, 100) }, ""), { class: small }),
        button(`again-${m.id}`, "Post it again", () => act(m, "again"), { class: small }),
        button(`delete-${m.id}`, "Delete", () => { removing = m.id; draw(); }, { class: small }),
      ));
    })));
  };

  /* ── the steps ───────────────────────────────────────────── */
  /** Add roles; one with staff power waits for an extra yes. */
  const add = (wanted) => {
    said = null;
    for (const role of wanted) {
      // A role of that name may be there already: use that one, as the bot does.
      const matches = data.roles.filter((r) => r.name.toLowerCase() === role.name.toLowerCase());
      if (!role.id && matches.length > 1) {
        said = { ok: false, text: `Several roles match ${role.name}. Choose one from existing roles.` };
        continue;
      }
      const real = role.id ? inServer(role) : matches[0];
      const mine = real ? { ...role, id: real.id, name: real.name, color: real.color } : { secondary: "", emoji: "", id: "", ...role };
      if ([...draft.roles, ...asking].some((r) => same(r, mine))) continue;
      if (real && real.refused) said = { ok: false, text: real.refused };
      else if (real && real.power && !allowed.some(a => a.id === real.id)) asking.push(mine);
      else if (draft.roles.length >= MOST) said = { ok: false, text: `A menu holds ${MOST} roles at most.` };
      else draft.roles.push(mine);
    }
    draw();
  };
  /** Begin with these choices: a ready-made menu, a copy, or a menu to change. */
  const start = (from, key, id = "", afterDelete = false) => {
    if (!afterDelete && !mayDiscard()) return;
    if (!key || id || menu) channel = "";
    suggestions.clear();
    draft = structuredClone(from);
    draft.roles = draft.roles.map((r) => ({ ...r }));
    ready = key;
    menu = id;
    openedMenus = data.menus;
    original = id ? structuredClone(from) : null;
    originalRevision = id ? data.menus.find(m => m.id === id)?.revision || "" : "";
    asking = [];
    removing = "";
    group = "";
    said = null;
    // The roles of a saved menu were chosen before; a copy asks nothing twice either.
    allowed = [];
    if (key && key !== "none") {
      // Suggestions only: leave out what is staff or can not be given here.
      const wanted = draft.roles;
      draft.roles = [];
      add(wanted);
      suggestions = new Set(draft.roles);
      asking = [];
    }
    draw();
    if (key === "" || id) { $("doing").focus({ preventScroll: true }); $("doing").scrollIntoView({ block: "start", behavior: "smooth" }); }
  };
  const move = (i, by) => { const [r] = draft.roles.splice(i, 1); draft.roles.splice(i + by, 0, r); draw(); };

  const drawRoles = () => {
    const label = roleLabels(data.roles);
    const list = h("ul", { class: "mb-3 divide-y divide-slate-800" }, draft.roles.map((role, i) => {
      const real = inServer(role);
      const title = label(real || role);
      const state = !role.id ? "new" : real ? "already in your server" : "deleted in Discord";
      const plain = `${small} !px-2.5`;
      return h("li", { class: "flex flex-wrap items-center gap-2 py-2" },
        h("input", { value: role.emoji, maxlength: 64, "aria-label": `Emoji of ${title}`, placeholder: "☺", class: `${field} w-12 text-center`, "data-key": `emoji-${i}`, oninput: (e) => { role.emoji = e.target.value.trim(); drawSide(); } }),
        h("span", { class: "min-w-0 flex-1 font-medium", color: real ? real.color : role.color }, title),
        h("span", { class: "text-xs text-slate-400" }, state),
        h("span", { class: "flex gap-1" },
          button(`up-${i}`, "↑", () => move(i, -1), { class: plain, "aria-label": `Move ${title} up`, disabled: i === 0 }),
          button(`down-${i}`, "↓", () => move(i, 1), { class: plain, "aria-label": `Move ${title} down`, disabled: i === draft.roles.length - 1 }),
          button(`drop-${i}`, "✕", () => { draft.roles.splice(i, 1); draw(); }, { class: plain, "aria-label": `Take ${title} off the menu` })));
    }));
    const rest = data.roles.filter((r) => !draft.roles.some((m) => m.id === r.id));
    const mine = h("select", { class: `${field} min-w-0 flex-1 basis-52 py-2.5`, "aria-label": "Add a role you have", "data-key": "have", onchange: (e) => { const r = rest.find((x) => x.id === e.target.value); if (r) add([{ id: r.id, name: r.name, emoji: "", color: r.color, secondary: "" }]); } },
      h("option", { value: "" }, "➕ Add a role you have…"),
      rest.map((r) => h("option", { value: r.id, disabled: !!r.refused }, r.refused ? `${label(r)} (the bot or you can't give this one)` : r.power ? `${label(r)} ⚠️ staff` : label(r))));
    const groups = h("select", { class: `${field} min-w-0 flex-1 basis-52 py-2.5`, "aria-label": "Add from a ready-made group", "data-key": "group", onchange: (e) => { group = e.target.value; draw(); } },
      h("option", { value: "" }, "📦 Add from a ready-made group…"),
      data.groups.map((g) => h("option", { value: g.label, selected: g.label === group }, g.label)));
    const chosen = data.groups.find((g) => g.label === group);
    const chips = chosen && h("div", { class: "mt-3 flex flex-wrap gap-2" }, chosen.roles.map((r, i) => {
      const {selected, removable} = groupChoice(draft.roles, r);
      const toggle = () => {
        if (!selected) return add([r]);
        if (!removable) {
          said = { ok: false, text: `Several roles match ${r.name}. Remove one by ID in the list above.` };
        } else {
          draft.roles = draft.roles.filter(m => m !== removable);
          said = null;
        }
        draw();
      };
      return pick(`chip-${i}`, h("span", { color: r.color }, `${r.emoji} ${r.name}`.trim()), selected, toggle, { class: `pick ${small}` });
    }));
    const name = h("input", { maxlength: 100, placeholder: "Name of a new role", "aria-label": "Name of a new role", class: `${field} min-w-0 flex-1 basis-40 py-2.5`, "data-key": "new-name" });
    const color = h("input", { type: "color", value: "#3498db", "aria-label": "Colour of the new role", class: "h-11 w-14 rounded-lg border border-slate-700 bg-slate-950 p-1" });
    const make = h("form", { class: "mt-3 flex flex-wrap items-center gap-2", onsubmit: (e) => { e.preventDefault(); if (name.value.trim()) add([{ name: name.value.trim(), color: color.value }]); $("steps").querySelector("[data-key=new-name]").focus(); } }, name, color, h("button", { class: quiet, disabled: busy }, "➕ Make a new role"));
    const clear = draft.roles.some((r) => suggestions.has(r)) && button("clear-suggestions", "Remove suggested roles", () => {
      draft.roles = draft.roles.filter((r) => !suggestions.has(r));
      draw();
    }, { class: small });
    return [staffQuestion(label), showStaff(draft.roles), clear, draft.roles.length ? list : h("p", { class: "mb-3 text-sm text-slate-300" }, "No roles yet."), row(mine, groups), chips, make, note("A new role is only made when you post.")];
  };

  const drawLook = () => {
    const box = h("details", { class: `${card} p-4`, open: lookOpen, ontoggle: (e) => { lookOpen = e.target.open; } },
      h("summary", { class: "cursor-pointer text-lg font-semibold", "data-key": "look" }, "🎨 Design ", h("span", { class: "text-sm font-normal text-slate-400" }, "colour, list or buttons, the count", data.banners.length && !demo ? ", a banner" : "")),
      h("p", { class: "mb-2 mt-3 text-sm font-medium" }, "Members pick from"),
      row(pick("style-list", "A list", draft.style === "dropdown", () => { draft.style = "dropdown"; draw(); }), pick("style-buttons", "Buttons", draft.style === "button", () => { draft.style = "button"; draw(); })),
      h("p", { class: "mb-2 mt-3 text-sm font-medium" }, "Colour of the bar"),
      row(data.themes.map((t) => pick(`theme-${t.key}`, [h("span", { color: t.color, "aria-hidden": "true" }, "● "), t.label], draft.theme === t.key, () => { draft.theme = t.key; draw(); }))),
      h("p", { class: "mb-2 mt-3 text-sm font-medium" }, "Show how many members have each role"),
      row(pick("count-no", "No", !draft.show_counts, () => { draft.show_counts = false; draw(); }), pick("count-yes", "Yes", draft.show_counts, () => { draft.show_counts = true; draw(); })),
      h("p", { class: "mb-2 mt-3 text-sm font-medium" }, "Show the title"),
      row(pick("message-title", "In the message", !draft.hide_title, () => { draft.hide_title = !draft.hide_title; draw(); }),
        draft.card_template && !demo && pick("banner-title", "On the banner", !draft.hide_banner_title, () => { draft.hide_banner_title = !draft.hide_banner_title; draw(); })),
      ...(demo ? [] : [
        h("p", { class: "mb-2 mt-3 text-sm font-medium" }, "Banner"),
        row(pick("card-no", "None", !draft.card_template, () => { draft.card_template = ""; draw(); }), data.banners.map((b) => pick(`card-${b.key}`, b.label, draft.card_template === b.key, () => { draft.card_template = b.key; draw(); }))),
        draft.card_template ? h("input", { value: draft.card_text, maxlength: 80, placeholder: "Second line on the banner", "aria-label": "Second line on the banner", class: `${field} mt-2 w-full py-2.5`, "data-key": "card-text", oninput: (e) => { draft.card_text = e.target.value; drawSide(); } }) : null,
      ]));
    return box;
  };

  const drawSteps = () => {
    const rule = data.rules.find((r) => r.key === draft.rule);
    const rules = rule ? data.rules : [...data.rules, { key: draft.rule, label: `${draft.rule} at most`, about: "" }];
    const recipe = data.ready.find((r) => r.key === ready);
    $("steps").replaceChildren(...[
      !menu && step("1. What is it for?",
        row(data.ready.map((r) => pick(`ready-${r.key}`, r.label, ready === r.key, () => start(r.draft, r.key))), pick("ready-none", "✨ Start empty", ready === "none", () => start(empty(), "none"))),
        note(recipe ? recipe.about + " Keep, remove or replace any suggested role." : "A ready-made menu brings suitable roles. You can change everything.")),
      step(menu ? "Which roles?" : "2. Which roles?", ...drawRoles().filter(Boolean)),
      step(menu ? "How many may a member pick?" : "3. How many may a member pick?",
        row(rules.map((r) => pick(`rule-${r.key}`, r.label, draft.rule === r.key, () => { draft.rule = r.key; draw(); }))), note(rule && rule.about)),
      step(menu ? "Words" : "4. Title and description",
        h("label", { class: "mb-3 block text-sm" }, h("span", { class: "mb-1 block font-medium" }, "Title"), h("input", { value: draft.title, maxlength: 100, class: `${field} w-full py-2.5`, "data-key": "title", oninput: (e) => { draft.title = e.target.value; drawSide(); } })),
        h("label", { class: "mb-3 block text-sm" }, h("span", { class: "mb-1 block font-medium" }, "Text under the title"), h("textarea", { rows: 4, maxlength: 2000, class: `${field} w-full`, "data-key": "words", oninput: (e) => { draft.description = e.target.value; drawSide(); } }, draft.description)),
      ),
      drawLook(),
    ].filter(Boolean));
  };

  const drawSide = () => { drawPreview(); drawFinish(); };
  const draw = () => {
    allowed = currentApprovals(allowed, draft.roles, data.roles);
    asking = pendingReviews(asking, draft.roles);
    const at = document.activeElement?.dataset?.key;
    $("doing").textContent = menu ? `Change “${data.menus.find((m) => m.id === menu)?.draft.title || draft.title}”` : "New menu";
    drawMine();
    drawSteps();
    drawSide();
    // The page is drawn anew: stay on the same button for who uses the keyboard.
    if (at && document.activeElement?.dataset?.key !== at) root.querySelector(`[data-key="${CSS.escape(at)}"]`)?.focus({ preventScroll: true });
  };

  /* ── saving ──────────────────────────────────────────────── */
  const send = async (fields) => {
    try {
      const body = new URLSearchParams({ csrf_token: root.dataset.csrf, ...fields });
      const r = await fetch(`/admin/${root.dataset.server}/role-menus`, { method: "POST", body, headers: { Accept: "application/json" } });
      return await r.json();
    } catch { return { ok: false, message: "Not confirmed. Reload and check your menus before trying again." }; }
  };
  /** The demo keeps the change on this page: `change` does what the bot would do. */
  const save = async (fields, change) => {
    if (busy) return null;
    // Lock the whole editor, including text fields, selects and keyboard input.
    root.inert = true;
    root.setAttribute("aria-busy", "true");
    busy = true;
    try {
      said = null;
      draw();
      const answer = demo ? { ok: true, message: "Done. This is the demo, so nothing is posted.", ...change() } : await send(fields);
      if (answer.state) {
        // A refresh may replace the menu a pending Delete showed, even under the same ID.
        removing = "";
        data = answer.state;
      }
      return answer;
    } finally {
      busy = false;
      root.inert = false;
      root.removeAttribute("aria-busy");
    }
  };
  async function post() {
    const answer = await save(
      { draft: JSON.stringify(draft), allow: JSON.stringify(allowed), ...(menu ? { menu, original: JSON.stringify(original), revision: originalRevision } : createFields(openedMenus, channel)) },
      () => {
        const id = menu || `demo-${Date.now()}`;
        const old = data.menus.find((m) => m.id === menu);
        const target = old || data.channels.find(c => c.id === channel);
        const now = { id, channel: old ? old.channel : target.name, channel_id: old ? old.channel_id : target.id, chat_kind: target.chat_kind, category: target.category, url: "", draft: structuredClone(draft) };
        data.menus = old ? data.menus.map((m) => (m === old ? now : m)) : [now, ...data.menus];
        return { menu: id };
      },
    );
    if (!answer) return;
    if (answer.ok && answer.menu) {
      menu = answer.menu;
      const saved = data.menus.find((m) => m.id === menu);
      // The new roles exist now; a second save must not ask for them again.
      if (saved && (demo || answer.state)) { originalRevision = saved.revision || ""; draft = structuredClone(saved.draft); original = structuredClone(saved.draft); }
      allowed = [];
    }
    // Even a refused staff review can follow partial role creation.
    if (!answer.ok) recoverRoles(draft.roles, answer.assigned);
    const staff = answer.staff || [];
    if (!answer.ok && !answer.state) allowed = [];
    if (staff.length) {
      // A stale local warning is not evidence of what the worker just saw.
      const current = answer.state?.roles.filter(r => staff.includes(r.id)) || [];
      if (current.length !== staff.length || current.some(r => !staffApproval(r))) {
        allowed = [];
        asking = [];
        said = { ok: false, text: "Reload the page and review the current staff roles." };
        draw();
        $("finish").scrollIntoView({ block: "nearest", behavior: "smooth" });
        return;
      }
      allowed = allowed.filter(a => !staff.includes(a.id));
      asking = current.map(r => ({ ...r, emoji: "", reviewSelected: true }));
    }
    said = staff.length ? null : { ok: answer.ok, text: savedMessage(answer), url: answer.url };
    draw();
    (staff.length ? $("steps").querySelector("[role=alert]") : $("finish")).scrollIntoView({ block: "nearest", behavior: "smooth" });
  }
  const act = async (m, what) => {
    const answer = await save({ menu: m.id, do: what, revision: m.revision || "" }, () => { if (what === "delete") data.menus = data.menus.filter((x) => x.id !== m.id); return {}; });
    if (!answer) return;
    removing = "";
    if (answer.ok && what === "delete" && menu === m.id) start(empty(), null, "", true);
    said = { ok: answer.ok, text: `${m.draft.title}: ${answer.message}`, url: answer.url };
    draw();
    $("finish").scrollIntoView({ block: "nearest", behavior: "smooth" });
  };

  draw();
})();
