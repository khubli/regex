// Light or dark, before the page paints. With no choice saved the page follows the device (prefers-color-scheme).
// The header's button (app.js) saves a choice; it is kept in this browser only.
try {
  const saved = localStorage.getItem("theme");
  if (saved === "light" || saved === "dark") document.documentElement.dataset.theme = saved;
} catch { /* storage blocked: follow the device */ }
