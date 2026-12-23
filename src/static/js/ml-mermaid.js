// Draws <pre class="mermaid"> blocks; loads the bundled library only when one is on the page.
(function () {
  var done = false;
  function run() {
    var nodes = document.querySelectorAll("pre.mermaid:not([data-processed])");
    if (!nodes.length) return;
    function draw() {
      window.mermaid.initialize({ startOnLoad: false, theme: "dark", securityLevel: "strict" });
      window.mermaid.run({ nodes: nodes }).catch(function () {});
    }
    if (window.mermaid) return draw();
    if (done) return;
    done = true;
    var s = document.createElement("script");
    s.src = "/static/js/libraries/mermaid-11.min.js";
    s.onload = draw;
    document.head.appendChild(s);
  }
  document.addEventListener("DOMContentLoaded", run);
  document.addEventListener("htmx:afterSwap", run);
})();
