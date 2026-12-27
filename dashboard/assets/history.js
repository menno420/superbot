// The history page works without this script. It turns the times into the reader's own
// time zone and puts a heading above every day.
"use strict";

(() => {
  const root = document.getElementById("history");
  const day = (d) => d.toLocaleDateString(undefined, { weekday: "long", day: "numeric", month: "long" });
  const now = new Date();
  const yesterday = new Date(now.getFullYear(), now.getMonth(), now.getDate() - 1);
  const called = (d) => (d.toDateString() === now.toDateString() ? "Today" : d.toDateString() === yesterday.toDateString() ? "Yesterday" : day(d));

  let last = "";
  for (const row of root.querySelectorAll("li[data-at]")) {
    const name = called(new Date(row.dataset.at));
    if (name !== last) {
      const heading = document.createElement("li");
      heading.className = "py-3 text-sm font-semibold";
      heading.textContent = name;
      row.before(heading);
      last = name;
    }
  }
  for (const time of root.querySelectorAll("time")) {
    const at = new Date(time.dateTime);
    const clock = at.toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit" });
    const own = time.closest("li[data-at]")?.dataset.at;
    // The heading says the day of the change itself; another moment names its own.
    time.textContent = own && new Date(own).toDateString() === at.toDateString() ? clock : `${called(at)} ${clock}`;
    time.title = at.toLocaleString();
  }
  document.getElementById("ask")?.focus();

  if ("demo" in root.dataset) {
    root.addEventListener("submit", (e) => {
      if (e.target.method !== "post") return;
      e.preventDefault();
      const said = document.createElement("span");
      said.className = "text-xs text-sky-300";
      said.setAttribute("role", "status");
      said.textContent = "Put back. This is the demo, so nothing changed.";
      e.target.replaceWith(said);
    });
  }
})();
