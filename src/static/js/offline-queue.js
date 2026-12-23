// Entries saved while offline wait in localStorage and are sent on reconnect.
(function () {
  const KEY = "ml-offline-queue";
  const read = () => JSON.parse(localStorage.getItem(KEY) || "[]");

  document.addEventListener("submit", (event) => {
    const form = event.target;
    if (navigator.onLine || !form.action.endsWith("/media_save")) return;
    event.preventDefault();
    event.stopImmediatePropagation();
    const body = new URLSearchParams(new FormData(form, event.submitter)).toString();
    localStorage.setItem(KEY, JSON.stringify([...read(), { url: form.action, body }]));
    alert("Saved on this device. It will be sent when you are back online.");
  }, true);

  async function flush() {
    const waiting = read();
    while (navigator.onLine && waiting.length) {
      const { url, body } = waiting[0];
      const response = await fetch(url, {
        method: "POST",
        body: new URLSearchParams(body),
        redirect: "manual",
      }).catch(() => null);
      // A redirect is the normal answer; anything else 400+ is kept for later.
      if (!response || response.status >= 400) return;
      waiting.shift();
      localStorage.setItem(KEY, JSON.stringify(waiting));
    }
  }

  window.addEventListener("online", flush);
  window.addEventListener("load", flush);
})();
