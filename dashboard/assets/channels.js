// The Channels page. The bot decides what works where; `whatWorks` works out the same
// answer here, to show what a type will change and to run the demo without a server.
// tests/unit/dashboard/test_channels_page.py compares the two.
"use strict";

/** Every choice as { "channel:1": { mining: true }, "category:2": {…}, guild: {…} }. */
const choicesOf = (data) =>
  Object.fromEntries(data.choices.map((c) => [c.scope === "guild" ? "guild" : `${c.scope}:${c.id}`, { ...c.features }]));

/**
 * Whether a feature is on in a place, and through which choice.
 * `path` goes from the place itself up to the server: ["channel:1", "category:2", "guild"].
 * `key` can also be one part of a feature (`data.parts`): its own choice comes first.
 */
const whatWorks = (data, choices, path, key) => {
  const whole = (data.parts || {})[key] || key;
  if (data.always_on.includes(whole)) return { on: true };
  const feature = data.features.find((f) => f.key === whole) || { needs: [] };
  const names = [...new Set([key, whole])];
  if (data.groups.includes(feature.group)) names.push(feature.group);
  let answer = { on: true };
  for (const at of path) {
    const here = choices[at] || {};
    const by = names.find((name) => name in here);
    if (by) { answer = { on: here[by], by, at }; break; }
  }
  if (!answer.on) return answer;
  for (const needed of feature.needs) {
    const other = whatWorks(data, choices, path, needed);
    if (!other.on) return { ...other, needs: true };
  }
  return answer;
};

if (typeof module !== "undefined") module.exports = { choicesOf, whatWorks };

if (typeof document !== "undefined") (() => {
  const root = document.getElementById("channels");
  const $ = (id) => document.getElementById(id);
  const $$ = (sel, from = root) => [...from.querySelectorAll(sel)];
  const demo = "demo" in root.dataset;
  let data = JSON.parse($("places-data").textContent);
  let choices = choicesOf(data);
  let open = null; // the button of the place that is shown
  let trying = null; // the type that is being looked at
  let busy = false;

  const names = Object.fromEntries(data.features.map((f) => [f.key, data.groups.includes(f.key) ? `${f.name} menu` : f.name]));
  // The page knows the plain names; a fresh answer from the bot has its own.
  const can = data.features.filter((f) => f.choose).map((f) => f.key);
  const place = () => open.dataset.place;
  const isCategory = () => place().startsWith("category:");
  const title = (b = open) => (b.dataset.place.startsWith("category:") ? b.dataset.name : `#${b.dataset.name}`);
  const pathOf = (b) => [b.dataset.place, ...(b.dataset.category ? [`category:${b.dataset.category}`] : []), "guild"];
  const above = () => (open.dataset.category ? "category" : "server");
  const list = (keys) => keys.map((k) => names[k] || k).join(", ");

  /* ── the choices from before a type, to put back ─────────── */
  const kept = {};
  const keptKey = () => `channels:${root.dataset.server}:${place()}`;
  const keep = (what) => {
    if (demo) { kept[keptKey()] = what; return; }
    try { what ? localStorage.setItem(keptKey(), JSON.stringify(what)) : localStorage.removeItem(keptKey()); } catch { /* private window */ kept[keptKey()] = what; }
  };
  const before = () => {
    if (kept[keptKey()]) return kept[keptKey()];
    try { return demo ? null : JSON.parse(localStorage.getItem(keptKey())); } catch { return null; }
  };

  /* ── showing ─────────────────────────────────────────────── */
  const typeOf = (at) => {
    const own = choices[at] || {};
    return data.types.find((t) => Object.entries(t.choices).every(([k, on]) => own[k] === on));
  };
  const say = (ok, text) => {
    $("said").textContent = text;
    $("said").className = `text-sm ${ok ? "text-sky-300" : "text-rose-300"}`;
  };
  const why = (state, key) => {
    if (state.needs) return `Off, because ${names[state.by]} is off ${state.at === place() ? "here" : "above"}.`;
    const word = state.on ? "On" : "Off";
    if (!state.by) return "On. Nobody chose otherwise.";
    const from = state.at === place() ? (isCategory() ? "chosen for this category" : "chosen for this channel")
      : state.at === "guild" ? "chosen for the whole server" : `from the category ${open.dataset.categoryName}`;
    return `${word}${state.by === key ? "" : ` with the ${names[state.by]}`}, ${from}.`;
  };
  /** Parts of a feature whose own choice makes them differ from that feature. */
  const partsApart = (all, path) => Object.entries(data.parts || {})
    .map(([part, whole]) => ({ part, whole, state: whatWorks(data, all, path, part) }))
    .filter(({ part, whole, state }) => state.by === part && state.on !== whatWorks(data, all, path, whole).on);
  const press = (buttons, chosen) => buttons.forEach((b) => b.setAttribute("aria-pressed", String(chosen(b))));

  const drawList = () => {
    for (const b of $$(".place")) {
      const type = typeOf(b.dataset.place);
      const own = Object.keys(choices[b.dataset.place] || {}).length;
      b.querySelector(".mark").textContent = b.dataset.quiet ? "⚠️" : type ? `${type.emoji} ${type.name}` : own ? `${own} own` : "";
      b === open ? b.setAttribute("aria-current", "true") : b.removeAttribute("aria-current");
    }
  };

  const drawAi = () => {
    const [scope, id] = place().split(":");
    const own = data.ai[scope][id];
    const category = open.dataset.category && data.ai.category[open.dataset.category];
    const words = { always_reply: "The AI joins in by itself", mention_only: "The AI answers only when somebody mentions it", disabled: "The AI stays quiet" };
    const mode = own || category || data.ai.server;
    const from = own ? "chosen here" : category ? `from the category ${open.dataset.categoryName}` : "chosen for the whole server";
    $("ai-says").textContent = data.ai.on ? `${words[mode]}, ${from}.` : "AI is off for the whole server. A choice here counts once you switch it on in the settings.";
    press($$("#ai button"), (b) => b.dataset.ai === (own || "inherit"));
    $("ai").querySelector("[data-ai=inherit]").textContent = `Same as ${above()}`;
  };

  const drawParts = (path) => {
    $("parts").replaceChildren(...partsApart(choices, path).map(({ part, whole, state }) => {
      const box = document.createElement("div");
      box.className = "mb-3 flex flex-wrap items-center gap-3 rounded-xl border border-amber-900/60 bg-amber-950/30 px-4 py-3 text-sm text-amber-200";
      const here = state.at === place();
      const from = here ? "chosen here" : state.at === "guild" ? "chosen for the whole server; change it on the server's page" : `chosen for the category ${open.dataset.categoryName}; change it there`;
      const text = document.createElement("span");
      text.textContent = `One part of ${names[whole]} is switched ${state.on ? "on" : "off"} separately: ${part}, ${from}.`;
      box.append(text);
      // Taking away an "on" of protection could switch it off here: nothing to press.
      if (here && (can.includes(whole) || !state.on)) {
        const button = document.createElement("button");
        button.type = "button";
        button.dataset.part = part;
        button.className = $("undo").className;
        button.textContent = "Remove this choice";
        box.append(button);
      }
      return box;
    }));
  };

  const drawPreview = () => {
    $("preview").hidden = !trying;
    press($$(".type"), (b) => trying && b.dataset.type === trying.slug);
    if (!trying) return;
    const next = { ...choices, [place()]: { ...choices[place()] } };
    for (const [k, on] of Object.entries(trying.choices)) on === null ? delete next[place()][k] : (next[place()][k] = on);
    const path = pathOf(open);
    const changed = can.map((k) => [k, whatWorks(data, choices, path, k).on, whatWorks(data, next, path, k).on]).filter(([, a, b]) => a !== b);
    const on = changed.filter(([, , b]) => b).map(([k]) => k);
    const off = changed.filter(([, , b]) => !b).map(([k]) => k);
    const own = choices[place()] || {};
    const already = Object.entries(trying.choices).every(([k, v]) => (own[k] ?? null) === v);
    $("preview-title").textContent = already ? `${title()} already has these choices.` : `${trying.name} for ${title()}`;
    $("turns-on").textContent = on.length ? `Turns on: ${list(on)}.` : "";
    $("turns-off").textContent = off.length ? `Turns off: ${list(off)}.` : "";
    const notes = [];
    if (!changed.length && !already) notes.push(trying.slug === "same" ? "What works here stays the same." : "What works here stays the same, also when the server's choices change later.");
    for (const { part, whole, state } of partsApart(next, path)) notes.push(`One part of ${names[whole]} stays ${state.on ? "on" : "off"}: ${part} has a choice of its own.`);
    if (isCategory() && !already) notes.push("Channels with a choice of their own keep it.");
    $("preview-note").textContent = notes.join(" ");
    $("use").hidden = already;
    $("use").textContent = trying.slug === "same" ? "Remove the choices" : `Use ${trying.name}`;
    $("cancel").textContent = already ? "Close" : "Cancel";
  };

  const draw = () => {
    drawList();
    if (!open) return;
    const path = pathOf(open);
    const own = choices[place()] || {};
    const filters = $("filters-here");
    filters.href = `${filters.href.split("#")[0]}#${place()}`;
    $("place-name").textContent = isCategory() ? `📁 ${title()}` : title();
    const works = can.filter((k) => whatWorks(data, choices, path, k).on);
    const rests = can.filter((k) => !works.includes(k));
    const says = !rests.length ? "Everything works here."
      : !works.length ? "Nothing from the list below works here."
      : works.length <= rests.length ? `Works here: ${list(works)}. The rest is off.`
      : `Everything works here, except ${list(rests)}.`;
    $("place-says").textContent = isCategory() ? `${says} This counts for its ${open.dataset.count} channels, unless one has its own choice.` : says;
    const quiet = open.dataset.quiet;
    $("place-quiet").hidden = !quiet;
    $("place-quiet").textContent = quiet === "commands"
      ? "Commands are not allowed in this channel, so nothing works here whatever you choose. Change that in Discord with !settings, under Command access."
      : "The bot can not see this channel or write in it, so nothing works here. Give it permission in Discord first.";
    drawParts(path);
    let extras = 0;
    for (const row of $$(".feature")) {
      const key = row.dataset.feature;
      if (!can.includes(key)) {
        // An "on" for protection may be what keeps it working here: nothing to press.
        row.hidden = !(key in own);
        extras += !row.hidden;
        row.querySelector(".choice").hidden = own[key] !== false;
      }
      const state = whatWorks(data, choices, path, key);
      row.querySelector(".why").textContent = why(state, key);
      row.classList.toggle("rests", !state.on);
      row.querySelector("[data-choose=same]").textContent = `Same as ${above()}`;
      press($$("[data-choose]", row), (b) => b.dataset.choose === (key in own ? (own[key] ? "on" : "off") : "same"));
    }
    $("extras").hidden = !extras;
    $("same-name").textContent = `Same as ${above()}`;
    const back = before();
    $("undo").hidden = !back;
    if (back) $("undo").textContent = `Put back what was here before ${back.type}`;
    drawAi();
    drawPreview();
  };

  const show = (button, focus) => {
    open = button;
    trying = null;
    say(true, "");
    root.classList.add("open");
    $("place").hidden = false;
    draw();
    if (focus) {
      $("place-name").focus({ preventScroll: true });
      if (root.getBoundingClientRect().top < 0 || innerWidth < 768) root.scrollIntoView();
    }
  };

  /* ── saving ──────────────────────────────────────────────── */
  const send = async (fields) => {
    if (busy) return null;
    busy = true;
    root.setAttribute("aria-busy", "true");
    say(true, "Saving…");
    let answer;
    try {
      const body = new URLSearchParams({ csrf_token: root.dataset.csrf, place: place(), ...fields });
      const r = await fetch(`/admin/${root.dataset.server}/channels`, { method: "POST", body, headers: { Accept: "application/json" } });
      answer = await r.json();
    } catch { answer = { ok: false, message: "That did not arrive. Check your connection and try again." }; }
    busy = false;
    root.removeAttribute("aria-busy");
    if (answer.places) { data = answer.places; choices = choicesOf(data); }
    return answer;
  };
  const inDemo = (change) => {
    const own = (choices[place()] = { ...choices[place()] });
    const was = {};
    for (const [k, on] of Object.entries(change)) {
      if ((own[k] ?? null) === on) continue;
      was[k] = own[k] ?? null;
      on === null ? delete own[k] : (own[k] = on);
    }
    return { ok: true, message: "Changed. This is the demo, so it is not saved.", before: was };
  };
  const choose = async (change, done) => {
    const answer = demo ? inDemo(change) : await send({ choices: JSON.stringify(change) });
    if (!answer) return;
    // Without a fresh answer the change itself is still known.
    if (answer.ok && !demo && !answer.places) inDemo(change);
    if (answer.ok && done) done(answer);
    draw();
    say(answer.ok, answer.message);
  };

  root.addEventListener("click", async (event) => {
    const b = event.target.closest("button");
    if (!b || busy) return;
    if (b.dataset.place) {
      history.replaceState(null, "", `#${b.dataset.place}`);
      show(b, true);
    } else if (b.id === "back") {
      root.classList.remove("open");
      $("place").hidden = true;
      const last = open;
      open = null;
      history.replaceState(null, "", location.pathname);
      drawList();
      last.focus();
    } else if (b.dataset.choose) {
      const key = b.closest(".feature").dataset.feature;
      if (b.getAttribute("aria-pressed") !== "true") await choose({ [key]: { on: true, off: false, same: null }[b.dataset.choose] });
    } else if (b.dataset.part) {
      await choose({ [b.dataset.part]: null });
    } else if (b.dataset.type) {
      trying = b.dataset.type === "same"
        ? { slug: "same", name: `Same as ${above()}`, choices: Object.fromEntries(can.filter((k) => k in (choices[place()] || {})).map((k) => [k, null])) }
        : data.types.find((t) => t.slug === b.dataset.type);
      draw();
      $("preview-title").focus({ preventScroll: true });
      $("preview").scrollIntoView({ block: "nearest" });
    } else if (b.id === "cancel") {
      trying = null;
      draw();
    } else if (b.id === "use") {
      const { name, choices: wanted } = trying;
      await choose(wanted, (answer) => {
        trying = null;
        if (answer.before && Object.keys(answer.before).length) keep({ type: name, before: answer.before });
      });
    } else if (b.id === "undo") {
      await choose(before().before, () => keep(null));
    } else if (b.dataset.ai) {
      if (b.getAttribute("aria-pressed") === "true") return;
      const answer = demo ? { ok: true, message: "Changed. This is the demo, so it is not saved." } : await send({ ai: b.dataset.ai });
      if (!answer) return;
      if (answer.ok && !answer.places) {
        const [scope, id] = place().split(":");
        b.dataset.ai === "inherit" ? delete data.ai[scope][id] : (data.ai[scope][id] = b.dataset.ai);
      }
      draw();
      say(answer.ok, answer.message);
    }
  });

  const asked = () => $$(".place").find((b) => b.dataset.place === decodeURIComponent(location.hash.slice(1)));
  addEventListener("hashchange", () => asked() && show(asked(), true));
  const first = asked() || (innerWidth >= 768 && $$(".place").find((b) => b.dataset.place.startsWith("channel:")));
  first ? show(first, false) : drawList();
})();
