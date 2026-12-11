// Filters on the circulars and products pages, the search key, then the service worker. Without script both pages show everything.

// Circulars: the selects hide rows and dates that do not match. Each choice is kept in the address (?product=upi&status=upcoming),
// so a refresh or a shared link shows the same list. On a phone the filters fold behind one button.
const filters = document.querySelector("[data-filters]");
if (filters) {
  const box = document.querySelector("[data-filter-box]");
  const params = new URLSearchParams(location.search);
  const FIELDS = { regulator: "regulator", sector: "sectors", product: "products", status: "status", role: "roles" };
  let chosen = 0;
  for (const name of Object.keys(FIELDS)) {
    const want = params.get(name);
    if (want && filters[name] && filters[name].querySelector(`option[value="${CSS.escape(want)}"]`)) { filters[name].value = want; chosen++; }
  }
  if (box) { box.hidden = false; box.open = chosen > 0 || !matchMedia("(max-width: 639px)").matches; }
  const apply = () => {
    const want = Object.entries(FIELDS).map(([name, key]) => [filters[name] ? filters[name].value : "", key])
      .map(([v, key]) => [key === "products" ? v.replace(/-/g, " ") : v, key]).filter(([v]) => v);
    for (const list of document.querySelectorAll(".due, [data-filtered]")) {
      let shown = 0;
      for (const li of list.children) {
        const ok = want.every(([v, key]) => (li.dataset[key] ?? "").split("|").includes(v));
        li.hidden = !ok;
        if (ok) shown++;
      }
      const none = list.parentElement.querySelector("[data-none]");
      if (none) none.hidden = shown > 0;
    }
    const url = new URL(location.href);
    let n = 0;
    for (const name of Object.keys(FIELDS)) {
      const v = filters[name] ? filters[name].value : "";
      if (v) { url.searchParams.set(name, v); n++; } else url.searchParams.delete(name);
    }
    const summary = box && box.querySelector("summary");
    if (summary) summary.textContent = n ? `Filter (${n})` : "Filter";
    history.replaceState(null, "", url);
  };
  filters.addEventListener("change", apply);
  apply();
}

// Products: the find box narrows the map to products and suites whose name matches.
const find = document.querySelector("[data-find]");
if (find) {
  find.hidden = false;
  const input = find.querySelector("input");
  input.addEventListener("input", () => {
    const q = input.value.trim().toLowerCase();
    let any = false;
    for (const sector of document.querySelectorAll("[data-sector]")) {
      let inSector = false;
      for (const suite of sector.querySelectorAll("[data-suite]")) {
        const suiteHit = suite.dataset.name.includes(q);
        let inSuite = false;
        for (const leaf of suite.querySelectorAll(".leaf")) {
          const hit = !q || suiteHit || leaf.dataset.name.includes(q);
          leaf.hidden = !hit;
          inSuite ||= hit;
        }
        suite.hidden = !inSuite;
        inSector ||= inSuite;
      }
      sector.hidden = !inSector;
      any ||= inSector;
    }
    document.querySelector("[data-none]").hidden = any;
  });
}

// The light/dark button: flips whichever theme shows now and saves the choice in this browser (theme.js reads it back).
const toggle = document.querySelector("[data-theme-toggle]");
if (toggle) {
  const root = document.documentElement, device = matchMedia("(prefers-color-scheme: dark)");
  const dark = () => root.dataset.theme ? root.dataset.theme === "dark" : device.matches;
  const label = () => {
    const text = dark() ? "Switch to light mode" : "Switch to dark mode";
    toggle.setAttribute("aria-label", text);
    toggle.title = text;
  };
  toggle.hidden = false;
  label();
  device.addEventListener("change", label);
  toggle.addEventListener("click", () => {
    root.dataset.theme = dark() ? "light" : "dark";
    try { localStorage.setItem("theme", root.dataset.theme); } catch { /* not saved: this page only */ }
    label();
  });
}

// Copy as Markdown on a change page: the entry's text from its <template>, then the page's own link.
for (const button of document.querySelectorAll("[data-copy]")) {
  const source = document.getElementById(button.dataset.copy);
  if (!source || !navigator.clipboard) continue;
  button.hidden = false;
  const label = button.textContent;
  button.addEventListener("click", async () => {
    const text = `${source.content.textContent.trim()}\n\n[Open in Regex](${location.href.split("#")[0]})\n`;
    try { await navigator.clipboard.writeText(text); button.textContent = "Copied"; } catch { button.textContent = "Could not copy"; }
    setTimeout(() => { button.textContent = label; }, 2000);
  });
}

// "/" anywhere but a form field goes to search: the header's box where it shows, else the search page.
document.addEventListener("keydown", (e) => {
  if (e.key !== "/" || document.documentElement.dataset.demo || e.ctrlKey || e.metaKey || e.altKey || e.target.closest("input, textarea, select, [contenteditable]")) return;
  const box = document.querySelector("#q") ?? document.querySelector("#nav-q");
  e.preventDefault();
  if (box && box.offsetParent !== null) box.focus(); else location.href = "/search";
});

// Registers the service worker, so the app installs and the last pages read open offline.
if ("serviceWorker" in navigator && !document.documentElement.dataset.demo) navigator.serviceWorker.register("/sw.js");
