// The page with the automatic filters. The bot decides what works where; `decide` works
// out the same answer here, so the page can say why and the demo runs without a server.
// tests/unit/dashboard/test_filters_page.py compares the two.
"use strict";

/** Every choice as { "channel:1": { caps: false }, "category:2": {…} }. */
const choicesOf = (data) => Object.fromEntries(data.choices.map((c) => [`${c.scope}:${c.id}`, { ...c.filters }]));

/** Every own action and number as { "channel:1": { spam_count: 10 } }. */
const valuesOf = (data) => Object.fromEntries(data.choices.map((c) => [`${c.scope}:${c.id}`, { ...(c.values || {}) }]));

/** The value of one setting closest to a place, and whose it is; `null` is the server's. */
const nearest = (values, path, name) => {
  for (const at of path) if ((values[at] || {})[name] !== undefined) return { value: values[at][name], from: at.split(":")[0] };
  return null;
};

/**
 * Whether filter `f` works in a place, and whose choice that is.
 * `path` goes from the place up: ["channel:1", "category:2"], or [] for the server.
 * The main switch of the message filters stands above all of it.
 */
const decide = (data, choices, path, f) => {
  const own = chosen(data, choices, path, f);
  if (!f.within) return own;
  // A part of another filter: nothing without that one.
  const whole = decide(data, choices, path, data.filters.find((x) => x.key === f.within));
  if (whole.on) return own;
  return { on: false, source: ["main", "skipped"].includes(whole.source) ? whole.source : "within", chosen: own.chosen };
};
const chosen = (data, choices, path, f) => {
  const answer = (on, source) => (f.feature === "automod" && !data.main ? { on: false, source: "main", chosen: on } : { on, source, chosen: on });
  for (const at of path) {
    const [scope, id] = at.split(":");
    const own = (choices[at] || {})[f.key];
    if (own !== undefined) return answer(own, scope);
    if (scope === "channel" && (data.skipped[f.feature] || []).includes(id)) return answer(false, "skipped");
  }
  return answer(f.on, "server");
};

if (typeof module !== "undefined") module.exports = { choicesOf, decide, nearest, valuesOf };

if (typeof document !== "undefined") (() => {
  const root = document.getElementById("filters");
  const $ = (id) => document.getElementById(id);
  const buttons = [...root.querySelectorAll(".place")];
  const demo = "demo" in root.dataset;
  let data = JSON.parse($("filters-data").textContent);
  let choices = choicesOf(data);
  let values = valuesOf(data);
  let open = null;
  let busy = false;
  let typedWords = {}; // what is typed for a list, so that a refused save does not lose it
  let undo = null; // { place, before, values } of the last change

  const card = "rounded-xl border border-slate-800 bg-slate-900/70";
  const quiet = "rounded-lg border border-slate-700 px-4 py-2.5 text-sm font-medium hover:border-sky-600";
  const field = "rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm";
  const h = (tag, props = {}, ...inner) => {
    const el = document.createElement(tag);
    for (const [k, v] of Object.entries(props)) {
      if (v === null || v === undefined || v === false) continue;
      if (k.startsWith("on") && typeof v === "function") el.addEventListener(k.slice(2), v);
      else if (k === "class") el.className = v;
      else el.setAttribute(k, v === true ? "" : v);
    }
    el.append(...inner.flat().filter((x) => x !== null && x !== undefined && x !== false));
    return el;
  };

  const pathOf = (b) => (b.dataset.place === "server" ? [] : [b.dataset.place, ...(b.dataset.category ? [`category:${b.dataset.category}`] : [])]);
  const title = (b) => (b.dataset.place.startsWith("channel:") ? `#${b.dataset.name}` : b.dataset.name);
  const isServer = () => open.dataset.place === "server";
  const isCategory = () => open.dataset.place.startsWith("category:");
  const filter = (key) => data.filters.find((f) => f.key === key);
  const lower = (s) => s.charAt(0).toLowerCase() + s.slice(1);
  /** What a place does differently: { off: [filters], on: [filters], skipped } */
  const differs = (b) => {
    const at = b.dataset.place;
    const own = choices[at] || {};
    const skipped = at.startsWith("channel:") ? data.filters.filter((f) => !f.within && own[f.key] === undefined && (data.skipped[f.feature] || []).includes(at.split(":")[1])) : [];
    const has = (on) => data.filters.filter((f) => own[f.key] === on);
    const rules = data.filters.filter((f) => f.place_settings.some((name) => (values[at] || {})[name] !== undefined));
    return { off: [...has(false), ...skipped], on: has(true), skipped, rules };
  };
  const names = (list) => list.map((f) => f.name).join(", ");
  const inWords = (d) => [d.off.length && `Allowed: ${names(d.off)}`, d.on.length && `Filtered: ${names(d.on)}`, d.rules.length && `Own rules: ${names(d.rules)}`].filter(Boolean).join(" · ");
  const inShort = (d) => {
    const parts = [...d.off.map((f) => `${f.name} allowed`), ...d.on.map((f) => `${f.name} filtered`), ...d.rules.map((f) => `${f.name}: own rules`)];
    return parts.length > 2 ? `${parts[0]} and ${parts.length - 1} more` : parts.join(", ");
  };
  const say = (ok, text) => {
    $("said").textContent = text;
    $("said").parentElement.classList.toggle("speaks", Boolean(text));
    $("said").className = `text-sm ${ok ? "text-sky-300" : "text-rose-300"}`;
  };

  /* ── saving ──────────────────────────────────────────────── */
  const send = async (fields) => {
    if (busy) return null;
    busy = true;
    root.setAttribute("aria-busy", "true");
    say(true, "Saving…");
    let answer;
    try {
      const body = new URLSearchParams({ csrf_token: root.dataset.csrf, ...fields });
      const r = await fetch(`/admin/${root.dataset.server}/filters`, { method: "POST", body, headers: { Accept: "application/json" } });
      answer = await r.json();
    } catch { answer = { ok: false, message: "Save not confirmed. Reload and check before retrying." }; }
    busy = false;
    root.removeAttribute("aria-busy");
    return answer;
  };
  /** Do `change` to what the page knows: only in the demo. */
  const save = async (fields, change, back = null, typed = []) => {
    const answer = demo ? { ok: true, message: "Changed. This is the demo, so it is not saved." } : await send(fields);
    if (!answer) return;
    if (answer.filters) { data = answer.filters; choices = choicesOf(data); values = valuesOf(data); }
    else if (answer.ok && demo) change();
    if (answer.ok) for (const label of typed) delete typedWords[label];
    if (answer.ok && demo) undo = back && (typeof back === "function" ? back(answer) : back);
    draw();
    say(answer.ok, answer.message);
  };
  /** Save choices and own values of one place; `null` is "same as above". */
  const choose = (place, change, here = {}) => {
    const own = choices[place] || {};
    const had = values[place] || {};
    const hadHere = Object.fromEntries(Object.keys(here).map((name) => [name, had[name] ?? null]));
    const at = place.split(":")[1];
    const was = Object.fromEntries(Object.keys(change).map((k) => [k, own[k] ?? ((data.skipped[filter(k).feature] || []).includes(at) ? false : null)]));
    return save(
      { place, choices: JSON.stringify(change), values: JSON.stringify(here) },
      () => {
        // The bot does the same: a skipped channel gets the choices the list stood for.
        const next = { ...own };
        for (const f of data.filters) if ((data.skipped[f.feature] || []).includes(at) && !f.within && next[f.key] === undefined && Object.keys(change).some((k) => filter(k).feature === f.feature)) next[f.key] = false;
        for (const feature of new Set(Object.keys(change).map((k) => filter(k).feature))) if (data.skipped[feature]) data.skipped[feature] = data.skipped[feature].filter((id) => id !== at);
        for (const [k, on] of Object.entries(change)) on === null ? delete next[k] : (next[k] = on);
        choices[place] = next;
        values[place] = Object.fromEntries(Object.entries({ ...had, ...here }).filter(([, v]) => v !== null));
      },
      (answer) => ({ place, before: answer.before || was, values: answer.before_values || hadHere }),
    );
  };
  const set = (feature, name, value, change) => save({ subsystem: feature, name, value: String(value) }, change);
  /** A server's own word list is a filter too, but it is saved as one thing. */
  const isList = (f) => f.feature === "word_list";
  const lists = () => data.filters.filter(isList);
  const saveList = (f, fields, change, typed) => save({ list: f ? f.key.split(":")[1] : "", ...fields }, change, null, typed);
  /** Save `on`, `action` or `text` of a filter for the whole server. */
  const put = (f, what, value) => {
    const change = () => (f[what] = value);
    if (isList(f)) return saveList(f, { values: JSON.stringify({ [{ on: "enabled", action: "action", text: "member_text" }[what]]: value }) }, change);
    return set(f.feature, { on: f.setting, action: f.action_setting, text: f.text_setting }[what], value, change);
  };

  /* ── pieces ──────────────────────────────────────────────── */
  const toggle = (on, label, press) => h("button", { type: "button", role: "switch", class: "switch", "aria-checked": String(Boolean(on)), "aria-label": label, onclick: () => press(!on) }, h("span", { class: "knob", "aria-hidden": "true" }), h("span", { class: "on", "aria-hidden": "true" }, "On"), h("span", { class: "off", "aria-hidden": "true" }, "Off"));
  const row = (...inner) => h("div", { class: "flex flex-wrap items-center gap-x-4 gap-y-2 py-3" }, ...inner);
  const text = (name, under, warn) => h("div", { class: "min-w-0 flex-1 basis-48" }, h("div", { class: "text-sm font-medium" }, name), under && h("div", { class: `text-xs ${warn ? "text-amber-300" : "text-slate-400"}` }, under));
  const box = (...rows) => h("div", { class: `mb-5 divide-y divide-slate-800 ${card} px-4` }, ...rows);
  const heading = (name, extra) => h("div", { class: "mb-2 flex items-center gap-4" }, h("h3", { class: "flex-1 text-lg font-semibold" }, name), extra);
  const notice = (...inner) => h("div", { class: "mb-4 flex flex-wrap items-center gap-3 rounded-xl border border-amber-900/60 bg-amber-950/30 px-4 py-3 text-sm text-amber-200" }, ...inner);
  const label = (f) => `${f.emoji} ${f.name}`;

  const DOES = { warn: "Remove and warn", remove: "Remove only", staff: "Only tell staff" };
  const NUMBERS = {
    spam_count: ["How many messages", 2, 50], spam_window_seconds: ["Within how many seconds", 1, 120, "Also counts for repeated messages and spam across channels."],
    duplicate_count: ["How many times the same", 2, 50], cross_channel_spam_count: ["How many messages", 2, 50],
    mentions_count: ["How many mentions", 2, 50], caps_percent: ["Percent in capitals", 1, 100],
  };
  const KINDS = { sexual_enabled: "Sexual", violence_enabled: "Violent", hate_enabled: "Hateful", harassment_enabled: "Bullying" };
  const opened = new Set(); // which "Change" parts stay open while drawing again

  const number = (feature, name, value, [words, min, max, note], change) => {
    const input = h("input", { type: "number", inputmode: "numeric", min, max, value, class: `${field} w-24`, "aria-label": words });
    return h("form", { class: "flex flex-wrap items-center gap-2 text-sm", novalidate: true, onsubmit: (e) => { e.preventDefault(); set(feature, name, input.value, () => change(Number(input.value))); } }, h("span", { class: "min-w-0 flex-1 basis-40" }, words, h("span", { class: "block text-xs text-slate-400" }, `From ${min} to ${max}.${note ? ` ${note}` : ""}`)), input, h("button", { type: "submit", class: quiet }, "Save"));
  };
  /** On a phone the switch stands next to the name, on a wide screen last. */
  const side = (el) => { el.classList.add("md:order-1"); return el; };
  const more = (key, words, ...inner) => {
    const part = h("details", { class: "basis-full md:order-2", open: opened.has(key) }, h("summary", { class: "cursor-pointer py-1 text-xs text-sky-300 underline" }, words), h("div", { class: "space-y-3 py-2" }, ...inner));
    part.addEventListener("toggle", () => (part.open ? opened.add(key) : opened.delete(key)));
    return part;
  };
  const does = (f) => {
    const pick = h("select", { class: field, "aria-label": `What happens: ${f.name}`, onchange: () => put(f, "action", pick.value) }, ...Object.entries(DOES).map(([v, words]) => h("option", { value: v, selected: f.action === v }, words)));
    return pick;
  };
  /** What it catches, with the numbers as they are now: "{spam_count} or more…". */
  const about = (f, path = []) => {
    const all = Object.assign({}, ...data.filters.map((x) => x.numbers));
    for (const name of f.place_settings) if (name in all) all[name] = nearest(values, path, name)?.value ?? all[name];
    return f.about.replace(/\{(\w+)\}/g, (_, name) => all[name]);
  };

  /** A server's own words for the member; empty is the bot's line, which the field shows. */
  const reads = (f) => {
    const input = h("input", { type: "text", maxlength: "200", value: f.text, placeholder: f.our_text, class: `${field} min-w-0 flex-1 basis-56`, "aria-label": `What the member reads: ${f.name}` });
    return more(`text-${f.key}`, "What the member reads",
      h("form", { class: "flex flex-wrap items-center gap-2 text-sm", onsubmit: (e) => { e.preventDefault(); put(f, "text", input.value.trim()); } }, h("span", { class: "text-slate-400" }, "@member,"), input, h("button", { type: "submit", class: quiet }, "Save")),
      h("p", { class: "text-xs text-slate-400" }, f.text ? `Empty it for our own line: “${f.our_text}”` : "This is our own line. Type yours to change it."));
  };

  /* ── a server's own word lists ───────────────────────────── */
  const wordsIn = (text) => [...new Set(text.split(/[\n,;]/).map((w) => w.trim().toLowerCase().replace(/\s+/g, " ")).filter(Boolean))];
  const counted = (n) => `${n} ${n === 1 ? "word" : "words"}`;
  let leaving = null; // the list somebody pressed Delete for
  /** In which places a list was switched on, in words. */
  const worksIn = (f) => {
    if (f.on) return "the whole server";
    return buttons.filter((b) => (choices[b.dataset.place] || {})[f.key] === true).map((b) => (b.dataset.place.startsWith("category:") ? `📁 ${title(b)}` : title(b))).join(", ");
  };
  const keeps = (el) => {
    const label = el.getAttribute("aria-label");
    el.value = typedWords[label] || "";
    el.addEventListener("input", () => (typedWords[label] = el.value));
    return el;
  };
  const wordsField = (label, rows) => keeps(h("textarea", { rows, maxlength: "60000", class: `${field} w-full`, placeholder: "One per line, or with commas", "aria-label": label }));
  const drawOneList = (f) => {
    const where = worksIn(f);
    const under = !f.words.length ? "No words yet. Add some to start." : `${counted(f.words.length)}. ${where ? `Works in: ${where}.` : "Works nowhere yet. Switch it on here for the whole server, or pick a channel and press Filter."}`;
    const typed = wordsField(`Words to add: ${f.name}`, 2);
    const name = h("input", { type: "text", maxlength: "40", value: f.name, class: `${field} min-w-0 flex-1`, "aria-label": `Name of the list: ${f.name}` });
    const gone = () => { data.filters = data.filters.filter((x) => x !== f); for (const own of Object.values(choices)) delete own[f.key]; };
    return row(
      text(label(f), `${under}${f.letters ? " It has a single letter, so it only works in channels you choose." : ""}`, !f.words.length || !where),
      side(toggle(f.on, f.name, (on) => put(f, "on", on))),
      does(f),
      more(`words-${f.key}`, `Words (${f.words.length})`,
        h("form", { class: "space-y-2", onsubmit: (e) => { e.preventDefault(); const added = wordsIn(typed.value); saveList(f, { add: typed.value }, () => (f.words = [...new Set([...f.words, ...added])].sort()), [`Words to add: ${f.name}`]); } }, typed, h("button", { type: "submit", class: quiet }, "Add")),
        f.words.length > 0 && h("ul", { class: "flex flex-wrap gap-2" }, ...f.words.map((w) => h("li", {}, h("button", { type: "button", class: "rounded-full border border-slate-700 px-3 py-1.5 text-sm hover:border-rose-300", "aria-label": `Take ${w} off ${f.name}`, onclick: () => saveList(f, { remove: w }, () => (f.words = f.words.filter((x) => x !== w))) }, `${w} ✕`))))),
      f.action !== "staff" && data.tell_member && reads(f),
      more(`list-${f.key}`, "Name, or delete",
        h("form", { class: "flex gap-2", onsubmit: (e) => { e.preventDefault(); saveList(f, { values: JSON.stringify({ name: name.value }) }, () => (f.name = name.value.trim())); } }, name, h("button", { type: "submit", class: quiet }, "Save")),
        leaving === f.key
          ? notice(h("span", { class: "min-w-0 flex-1 basis-56" }, h("strong", {}, `Delete ${f.name}? `), `${where && f.words.length ? `These words are then allowed in: ${where}.` : "It works nowhere now."} The history can bring it back.`),
              h("button", { type: "button", class: "rounded-lg border border-rose-700 px-4 py-2 font-medium text-rose-200 hover:bg-rose-950", onclick: () => { leaving = null; saveList(f, { delete: "true" }, gone); } }, "Delete it"),
              h("button", { type: "button", class: quiet, onclick: () => { leaving = null; draw(); } }, "Keep it"))
          : h("button", { type: "button", class: quiet, onclick: () => { leaving = f.key; draw(); } }, "Delete this list")),
    );
  };
  const drawLists = () => {
    const own = lists();
    const name = keeps(h("input", { type: "text", maxlength: "40", required: true, class: `${field} w-full`, placeholder: "Name, such as Swearing or Spoilers", "aria-label": "Name of the new list" }));
    const words = wordsField("Words of the new list", 4);
    /** `fields` are what was typed for it, to empty once it is saved. */
    const create = async (made, typed, fields = []) => {
      const id = `list:${Date.now()}`;
      await saveList(null, { values: JSON.stringify({ name: made }), add: typed }, () => data.filters.push({
        key: id, feature: "word_list", setting: `${id}_enabled`, emoji: "📃", name: made, about: "Messages with one of its words.", on: false, action: "remove",
        action_setting: `${id}_action`, within: null, numbers: {}, place_settings: [`${id}_action`], text: "", text_setting: `${id}_text`, our_text: filter("words").our_text,
        words: wordsIn(typed).sort(), letters: wordsIn(typed).some((w) => w.replace(/\*/g, "").length < 2) }), fields);
      // The button for it is gone: go on with the new list.
      if (document.activeElement === document.body) [...document.querySelectorAll("[role=switch]")].find((el) => el.getAttribute("aria-label") === made)?.focus({ preventScroll: true });
    };
    const make = h("form", { class: "space-y-2 py-3", onsubmit: (e) => { e.preventDefault(); create(name.value.trim(), words.value, ["Name of the new list", "Words of the new list"]); } },
      h("p", { class: "text-sm font-medium" }, own.length ? "Another list" : "Make a list"),
      name, words, h("button", { type: "submit", class: quiet }, "Make the list"),
      h("p", { class: "text-xs text-slate-400" }, "A new list is off, and only removes: no warnings. A single letter catches every message with that letter, so such a list works only in channels you choose."));
    const room = own.length < 10;
    const taken = own.map((f) => f.name.toLowerCase());
    const ready = room ? (data.ready || []).filter((one) => !taken.includes(one.name.toLowerCase())) : [];
    const start = ready.length > 0 && more("ready", `Start with a ready-made list (${ready.length})`,
      h("p", { class: "text-xs text-slate-400" }, "Look through the words first. The list you add is yours: it starts off, and you can change it."),
      ...ready.map((one) => row(
        text(one.name, one.about),
        side(h("button", { type: "button", class: quiet, "aria-label": `Add the list ${one.name}`, onclick: () => create(one.name, one.words.join("\n")) }, "Add")),
        more(`ready-${one.key}`, `See the ${counted(one.words.length)}`, h("p", { class: "break-words text-sm text-slate-300" }, one.words.join(", "))))));
    return [heading("Your own lists"), box(...own.map(drawOneList), start, room ? make : h("p", { class: "py-3 text-sm text-slate-300" }, "This server has 10 lists, and that is the most."))];
  };

  const untold = (list) => !data.staff_log && list.some((f) => f.on && f.action === "staff");
  const staffNotice = () => notice(h("span", { class: "min-w-0 flex-1 basis-56" }, h("strong", {}, "Staff are not told yet. "), "“Only tell staff” needs a log channel for staff."), h("a", { href: demo ? "/demo#logging-mod_channel" : `/admin/${root.dataset.server}#logging-mod_channel`, class: "rounded-lg border border-amber-700 px-4 py-2 font-medium text-amber-200 hover:bg-amber-950" }, "Fix it"));

  /* ── the whole server ────────────────────────────────────── */
  const drawServer = () => {
    const out = [];
    const different = buttons.filter((b) => b.dataset.place !== "server").map((b) => [b, differs(b)]).filter(([, d]) => d.off.length || d.on.length || d.rules.length);
    out.push(heading("Where it is different"));
    out.push(different.length
      ? box(...different.map(([b, d]) => row(
          h("button", { type: "button", class: "min-w-0 flex-1 basis-48 text-left", onclick: () => go(b) }, h("span", { class: "block text-sm font-medium underline decoration-slate-600" }, b.dataset.place.startsWith("category:") ? `📁 ${title(b)}` : title(b)), h("span", { class: "block text-xs text-amber-300" }, inWords(d))),
          h("button", { type: "button", class: quiet, "aria-label": `${title(b)}: same as the server`, onclick: () => choose(b.dataset.place, Object.fromEntries([...d.off, ...d.on].map((f) => [f.key, null])), Object.fromEntries(Object.keys(values[b.dataset.place] || {}).map((name) => [name, null]))) }, "Same as the server"))))
      : h("p", { class: "mb-5 text-sm text-slate-300" }, "Nowhere. Every channel follows what you choose here. Pick a channel to make an exception."));

    const messages = data.filters.filter((f) => f.feature === "automod");
    out.push(heading("Message filters", toggle(data.main, "Message filters", (on) => set("automod", "enabled", on, () => (data.main = on)))));
    if (!data.main) out.push(notice(h("span", {}, h("strong", {}, "None of these work now. "), "Switch message filters on to start them. Your choices stay.")));
    if (untold(data.filters)) out.push(staffNotice());
    const list = box(...messages.map((f) => row(
      text(label(f), `${about(f)}${f.within ? (filter(f.within).on ? " Off lets it stay." : ` Allowed now, because ${lower(filter(f.within).name)} are allowed.`) : ""}`),
      side(toggle(f.on, f.name, (on) => set(f.feature, f.setting, on, () => (f.on = on)))),
      f.on && f.action_setting && does(f),
      Object.keys(f.numbers).length > 0 && more(f.key, "Change the numbers", ...Object.entries(f.numbers).map(([name, value]) => number(f.feature, name, value, NUMBERS[name], (v) => (f.numbers[name] = v))),
        f.about.includes("{spam_window_seconds}") && !("spam_window_seconds" in f.numbers) && h("p", { class: "text-xs text-slate-400" }, "The seconds are shared. You change them under Spam.")),
      f.on && f.text_setting && f.action !== "staff" && data.tell_member && reads(f),
    )));
    if (!data.main) list.classList.add("rests");
    out.push(list);

    const words = filter("words");
    out.push(heading("Blocked words", toggle(words.on, "Blocked words", (on) => set(words.feature, words.setting, on, () => (words.on = on)))));
    const word = h("input", { type: "text", maxlength: "100", class: `${field} min-w-0 flex-1`, placeholder: "A word to block", "aria-label": "A word to block" });
    out.push(box(
      row(text(data.words.length ? `🚫 Your list: ${data.words.length} ${data.words.length === 1 ? "word" : "words"}` : "🚫 Your list is empty", data.words.length ? null : words.on ? "On, but not finished. Add a word to start." : null, true), words.on && does(words), words.on && words.action !== "staff" && data.tell_member && reads(words)),
      h("div", { class: "py-3" },
        h("form", { class: "flex gap-2", onsubmit: (e) => { e.preventDefault(); const w = word.value.trim().toLowerCase(); save({ add: w }, () => { if (w && !data.words.includes(w)) data.words = [...data.words, w].sort(); }); } }, word, h("button", { type: "submit", class: quiet }, "Add")),
        h("p", { class: "mt-2 text-xs text-slate-400" }, "A star at the end catches longer words too: spam* also catches spammer."),
        data.words.length > 0 && more("list", "See the list", h("ul", { class: "flex flex-wrap gap-2" }, ...data.words.map((w) => h("li", {}, h("button", { type: "button", class: "rounded-full border border-slate-700 px-3 py-1.5 text-sm hover:border-rose-300", "aria-label": `Take ${w} off the list`, onclick: () => save({ remove: w }, () => (data.words = data.words.filter((x) => x !== w))) }, `${w} ✕`)))))),
      row(text("Catch hidden spellings too", `Such as b4dword or b a d w o r d.${lists().length ? " Counts for your own lists too." : ""}`), toggle(data.strict, "Catch hidden spellings too", (on) => save({ strict: on ? "true" : "" }, () => (data.strict = on)))),
    ));

    out.push(...drawLists());

    const pictures = filter("pictures");
    out.push(heading("Pictures", toggle(pictures.on, "Picture filter", (on) => set(pictures.feature, pictures.setting, on, () => (pictures.on = on)))));
    out.push(box(row(text(label(pictures), `${pictures.about} What it catches is removed, and the member is warned.`), more("pictures", "What it looks for",
      ...Object.entries(KINDS).map(([name, words]) => h("div", { class: "flex items-center gap-4 text-sm" }, h("span", { class: "flex-1" }, words), toggle(data.picture_kinds[name], words, (on) => set("image_moderation", name, on, () => (data.picture_kinds[name] = on))))),
      number("image_moderation", "threshold_percent", data.picture_kinds.threshold_percent, ["How sure it must be, in percent", 50, 100], (v) => (data.picture_kinds.threshold_percent = v))), pictures.on && data.tell_member && reads(pictures))));

    out.push(heading("Telling the member"));
    out.push(box(row(text("💬 Say why a message was removed", "One line in the channel, gone after 10 seconds. You can write your own under each filter."), toggle(data.tell_member, "Say why a message was removed", (on) => set("automod", "tell_member", on, () => (data.tell_member = on))))));

    out.push(heading("Who is left alone"));
    const roles = (feature, words) => {
      const chosen = data.skip_roles[feature];
      const known = data.roles.map((r) => r.id);
      const all = [...data.roles, ...chosen.filter((id) => !known.includes(id)).map((id) => ({ id, name: `No longer there (${id})` }))];
      const ticks = all.map((r) => h("label", { class: "flex items-center gap-2 py-1 text-sm" }, h("input", { type: "checkbox", value: r.id, checked: chosen.includes(r.id) }), r.name));
      return row(text(words, chosen.length ? all.filter((r) => chosen.includes(r.id)).map((r) => r.name).join(", ") : "Nobody else."), more(`roles-${feature}`, "Choose roles", ...ticks, h("button", { type: "button", class: quiet, onclick: () => { const ids = ticks.map((t) => t.firstChild).filter((i) => i.checked).map((i) => i.value); set(feature, "exempt_roles", ids.join(","), () => (data.skip_roles[feature] = ids)); } }, "Save")));
    };
    out.push(box(
      row(text("🛡️ Staff", "No filter touches what your moderators and administrators write."), toggle(data.skip_staff, "Leave staff alone", (on) => set("automod", "skip_staff", on, () => (data.skip_staff = on)))),
      roles("automod", "Roles the message filters skip"),
      roles("image_moderation", "Roles the picture filter skips"),
    ));
    return out;
  };

  /* ── one channel or category ─────────────────────────────── */
  const above = () => (open.dataset.category ? "category" : "server");
  // For one place the words are about the messages, not the filter: "On" was read as "links are allowed".
  const why = (state, mine, f) => {
    const word = state.on ? "Filtered" : "Allowed";
    if (state.source === "main") return `Allowed, because message filters are off for the whole server.${mine && state.chosen ? " Your choice waits." : ""}`;
    if (state.source === "server") return `${word}, like the server`;
    if (state.source === "within") return `Allowed, because ${lower(filter(f.within).name)} are allowed here`;
    if (state.source === "skipped") return "Allowed: all message filters skip this channel";
    if (state.source === "category") return isCategory() ? `${word}: chosen for this category` : `${word}, from the category ${open.dataset.categoryName}`;
    return `${word}: chosen for this channel`;
  };
  /** The action and numbers of one filter in the open place, folded away. */
  const here = (f, place, path) => {
    const own = values[place] || {};
    const up = path.slice(1);
    const save = (name, value) => choose(place, {}, { [name]: value });
    const aboveIs = nearest(values, up, f.action_setting)?.value ?? f.action;
    const pick = h("select", { class: field, "aria-label": `What happens here: ${f.name}`, onchange: () => save(f.action_setting, pick.value || null) },
      h("option", { value: "", selected: own[f.action_setting] === undefined }, `Same as ${above()} (${lower(DOES[aboveIs])})`),
      ...Object.entries(DOES).map(([v, words]) => h("option", { value: v, selected: own[f.action_setting] === v }, words)));
    const parts = [h("div", { class: "flex flex-wrap items-center gap-2 text-sm" }, h("span", { class: "min-w-0 flex-1 basis-40" }, "What happens here"), pick)];
    for (const name of f.place_settings.filter((n) => n !== f.action_setting)) {
      const [words, min, max] = NUMBERS[name];
      const same = nearest(values, up, name)?.value ?? f.numbers[name];
      const input = h("input", { type: "number", inputmode: "numeric", min, max, value: own[name] ?? same, class: `${field} w-24`, "aria-label": `${words} here: ${f.name}` });
      parts.push(h("form", { class: "flex flex-wrap items-center gap-2 text-sm", novalidate: true, onsubmit: (e) => { e.preventDefault(); save(name, input.value); } },
        h("span", { class: "min-w-0 flex-1 basis-40" }, words, h("span", { class: "block text-xs text-slate-400" }, own[name] === undefined ? `Same as the ${above()}. From ${min} to ${max}.` : `The ${above()} has ${same}. From ${min} to ${max}.`)),
        input, h("button", { type: "submit", class: quiet }, "Save"),
        own[name] !== undefined && h("button", { type: "button", class: quiet, "aria-label": `${words}: same as ${above()}`, onclick: () => save(name, null) }, `Same as ${above()}`)));
    }
    if (Object.keys(f.numbers).some((n) => !f.place_settings.includes(n))) parts.push(h("p", { class: "text-xs text-slate-400" }, "This filter looks at all channels together, so its number is the same everywhere."));
    return more(`here-${f.key}`, "Change what happens here", ...parts);
  };
  const drawPlace = () => {
    const place = open.dataset.place;
    const own = choices[place] || {};
    const path = pathOf(open);
    const d = differs(open);
    const out = [];
    if (isCategory()) out.push(h("p", { class: "mb-3 text-sm text-slate-300" }, `This counts for its ${open.dataset.count} channels, unless one has its own choice.`));
    if ("stuck" in open.dataset) out.push(notice(h("span", {}, h("strong", {}, "The bot can not remove messages here. "), "Give it Manage Messages in this channel, in Discord.")));
    if (d.off.length) out.push(notice(h("span", { class: "min-w-0 flex-1 basis-56" }, h("strong", {}, `Allowed here: ${d.off.map((f, n) => (n ? lower(f.name) : f.name)).join(", ")}. `), `These messages stay in ${isCategory() ? "this category" : "this channel"}. Everything else follows ${d.on.length || d.rules.length ? "your choices below" : `the ${above()}`}.`)));
    const pictures = filter("pictures");
    const section = (name, list) => {
      out.push(heading(name));
      out.push(box(...list.map((f) => {
        const state = decide(data, choices, path, f);
        const chosen = own[f.key] === undefined ? (state.source === "skipped" ? "off" : "same") : own[f.key] ? "on" : "off";
        const b = (value, words) => h("button", { type: "button", "data-choose": value, "aria-pressed": String(chosen === value), onclick: () => chosen !== value && choose(place, { [f.key]: { on: true, off: false, same: null }[value] }) }, words);
        const waits = state.on && (f.key === "words" ? !data.words.length : isList(f) && !f.words.length) ? " The list of words is still empty." : "";
        const mine = own[f.key] !== undefined || d.rules.includes(f) || ["skipped", "main"].includes(state.source);
        const action = nearest(values, path, f.action_setting);
        const then = state.on && action && action.value !== f.action ? ` Here: ${lower(DOES[action.value])}.` : "";
        return row(text(label(f), `${why(state, own[f.key] !== undefined, f).replace(/\.$/, "")}. ${about(f, path)}${then}${waits}`, mine), h("div", { class: "choice", role: "group", "aria-label": f.name }, b("on", "Filter"), b("off", "Allow"), b("same", `Same as ${above()}`)), state.on && f.place_settings.length > 0 && here(f, place, path));
      })));
    };
    section("Message filters", data.filters.filter((f) => f.feature === "automod"));
    if (!data.main) out.splice(out.length - 1, 0, notice(h("span", { class: "min-w-0 flex-1 basis-56" }, "Message filters are off for the whole server, so these wait."), h("button", { type: "button", class: "rounded-lg border border-amber-700 px-4 py-2 font-medium text-amber-200 hover:bg-amber-950", onclick: () => go(buttons[0]) }, "Go to Whole server")));
    section("Blocked words", [filter("words"), ...lists()]);
    section("Pictures", [pictures]);
    return out;
  };

  /* ── showing ─────────────────────────────────────────────── */
  const drawList = () => {
    for (const b of buttons) {
      const d = b.dataset.place === "server" ? null : differs(b);
      b.querySelector(".own").textContent = d ? inShort(d) : "";
      b === open ? b.setAttribute("aria-current", "true") : b.removeAttribute("aria-current");
    }
  };
  const draw = () => {
    drawList();
    if (!open) return;
    $("place-name").textContent = isServer() ? "Whole server" : isCategory() ? `📁 ${title(open)}` : title(open);
    $("undo").hidden = !undo;
    if (undo) $("undo").textContent = undo.place === open.dataset.place ? "Undo" : `Undo for ${title(buttons.find((b) => b.dataset.place === undo.place))}`;
    const at = document.activeElement && $("body").contains(document.activeElement) ? document.activeElement.getAttribute("aria-label") : null;
    const group = document.activeElement?.closest?.(".choice")?.getAttribute("aria-label");
    const pressed = document.activeElement?.dataset?.choose;
    $("body").replaceChildren(...(isServer() ? drawServer() : drawPlace()));
    // Keep the keyboard where it was: everything was drawn again.
    const same = group ? $("body").querySelector(`.choice[aria-label="${group}"] [data-choose="${pressed}"]`) : at && [...$("body").querySelectorAll("[aria-label]")].find((el) => el.getAttribute("aria-label") === at);
    if (same) same.focus({ preventScroll: true });
  };
  const show = (button, focus) => {
    open = button;
    undo = null;
    say(true, "");
    root.classList.add("open");
    $("place").hidden = false;
    draw();
    if (focus) {
      $("place-name").focus({ preventScroll: true });
      if (root.getBoundingClientRect().top < 0 || innerWidth < 768) root.scrollIntoView();
    }
  };
  const go = (button) => {
    if (busy) return;
    history.replaceState(null, "", `#${button.dataset.place}`);
    show(button, true);
  };
  for (const b of buttons) b.addEventListener("click", () => go(b));
  if (demo) $("undo").addEventListener("click", () => undo && choose(undo.place, undo.before, undo.values));
  $("back").addEventListener("click", () => {
    root.classList.remove("open");
    $("place").hidden = true;
    const last = open;
    open = null;
    history.replaceState(null, "", location.pathname);
    drawList();
    last.focus();
  });

  const asked = () => buttons.find((b) => b.dataset.place === decodeURIComponent(location.hash.slice(1)));
  addEventListener("hashchange", () => asked() && show(asked(), true));
  const first = asked() || (innerWidth >= 768 && buttons[0]);
  first ? show(first, false) : drawList();
})();
