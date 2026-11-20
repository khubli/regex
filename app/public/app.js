// Registers the service worker, so the app installs and the last pages read open offline.
if ("serviceWorker" in navigator) navigator.serviceWorker.register("/sw.js");

// The "rules as on" date applies as soon as it is picked; without scripts the Go button does the same.
document.documentElement.classList.add("js");
document.addEventListener("DOMContentLoaded", () => {
  const input = document.getElementById("asof");
  if (input) input.addEventListener("change", () => { if (input.value) input.form.submit(); });
});
