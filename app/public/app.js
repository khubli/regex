// Registers the service worker, so the app installs and the last pages read open offline.
if ("serviceWorker" in navigator) navigator.serviceWorker.register("/sw.js");

