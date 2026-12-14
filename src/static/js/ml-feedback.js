/* Feedback for every action, and a command palette (Ctrl+K).
 * Servers answer an htmx request with HX-Trigger: {"ml:saved": "text"} (or ml:error);
 * this shows a toast, so no change ever happens silently. */
(function () {
  function stack() {
    var el = document.getElementById("ml-toasts");
    if (!el) {
      el = document.createElement("div");
      el.id = "ml-toasts";
      el.setAttribute("role", "status");
      el.setAttribute("aria-live", "polite");
      document.body.appendChild(el);
    }
    return el;
  }
  function toast(text, kind) {
    var t = document.createElement("div");
    t.className = "ml-toast ml-toast-" + (kind || "ok");
    t.textContent = text;
    stack().appendChild(t);
    setTimeout(function () { t.classList.add("ml-toast-out"); }, 2600);
    setTimeout(function () { t.remove(); }, 3200);
  }
  window.mlToast = toast;
  document.addEventListener("ml:saved", function (e) {
    toast(typeof e.detail === "string" ? e.detail : (e.detail && e.detail.value) || "Saved", "ok");
  });
  document.addEventListener("ml:error", function (e) {
    toast(typeof e.detail === "string" ? e.detail : (e.detail && e.detail.value) || "Something went wrong", "error");
  });
  document.addEventListener("htmx:responseError", function () { toast("Could not save. Try again.", "error"); });
  document.addEventListener("htmx:sendError", function () { toast("No connection. Nothing was saved.", "error"); });

  /* Command palette: filters the sidebar links; Enter opens the first match, or searches. */
  function palette() {
    if (document.getElementById("ml-palette")) { return; }
    var links = Array.prototype.slice.call(document.querySelectorAll("aside nav a[href]")).map(function (a) {
      return { text: a.textContent.trim().replace(/\s+/g, " "), href: a.getAttribute("href") };
    }).filter(function (l) { return l.text; });
    var box = document.createElement("div");
    box.id = "ml-palette";
    box.innerHTML = '<div class="ml-palette-box"><input type="text" placeholder="Go to a page, or press Enter to search" aria-label="Command palette"><ul></ul></div>';
    document.body.appendChild(box);
    var input = box.querySelector("input");
    var list = box.querySelector("ul");
    function render() {
      var q = input.value.trim().toLowerCase();
      var hits = links.filter(function (l) { return !q || l.text.toLowerCase().indexOf(q) !== -1; }).slice(0, 8);
      list.innerHTML = "";
      hits.forEach(function (l) {
        var li = document.createElement("li");
        var a = document.createElement("a");
        a.href = l.href;
        a.textContent = l.text;
        li.appendChild(a);
        list.appendChild(li);
      });
      return hits;
    }
    function close() { box.remove(); }
    input.addEventListener("input", render);
    input.addEventListener("keydown", function (e) {
      if (e.key === "Escape") { close(); }
      if (e.key === "Enter") {
        var hits = render();
        if (hits.length) { window.location.href = hits[0].href; }
        else if (input.value.trim()) { window.location.href = "/search?q=" + encodeURIComponent(input.value.trim()); }
      }
    });
    box.addEventListener("click", function (e) { if (e.target === box) { close(); } });
    render();
    input.focus();
  }
  document.addEventListener("keydown", function (e) {
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
      e.preventDefault();
      palette();
    }
  });
})();
