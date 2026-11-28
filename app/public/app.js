// Filters on the circulars and products pages, then the service worker. Without script both pages show everything.

// Circulars: the three selects hide rows and dates that do not match. ?product=<slug> picks a product on arrival.
const filters = document.querySelector("[data-filters]");
if (filters) {
  filters.hidden = false;
  const want = new URLSearchParams(location.search).get("product");
  if (want && filters.product.querySelector(`option[value="${CSS.escape(want)}"]`)) filters.product.value = want;
  const apply = () => {
    const reg = filters.regulator.value, sector = filters.sector.value, product = filters.product.value.replace(/-/g, " ");
    for (const list of document.querySelectorAll(".due, [data-filtered]")) {
      let shown = 0;
      for (const li of list.children) {
        const ok = (!reg || li.dataset.regulator === reg) && (!sector || li.dataset.sectors.split("|").includes(sector))
          && (!product || li.dataset.products.split("|").includes(product));
        li.hidden = !ok;
        if (ok) shown++;
      }
      const none = list.parentElement.querySelector("[data-none]");
      if (none) none.hidden = shown > 0;
    }
    const url = new URL(location.href);
    if (filters.product.value) url.searchParams.set("product", filters.product.value); else url.searchParams.delete("product");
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

// Registers the service worker, so the app installs and the last pages read open offline.
if ("serviceWorker" in navigator && !document.documentElement.dataset.demo) navigator.serviceWorker.register("/sw.js");
