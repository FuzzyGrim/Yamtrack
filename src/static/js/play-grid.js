// Play day grid: a tap marks or clears a day, a vertical drag sets its hours.
document.querySelectorAll("[data-play-grid]").forEach((grid) => {
  const STEP_PX = 12; // one half hour per step of drag
  let cell = null;
  let startY = 0;
  let base = 0;
  let next = 0;
  let dragged = false;

  const paint = (el, hours) => {
    el.querySelector("[data-label]").textContent = hours ? hours + " h" : "-";
    el.classList.toggle("bg-indigo-600", hours > 0);
    el.classList.toggle("text-white", hours > 0);
    el.classList.toggle("bg-[#23272b]", !hours);
    el.classList.toggle("text-gray-400", !hours);
  };

  const save = async (el, hours) => {
    const previous = Number(el.dataset.hours);
    paint(el, hours);
    const body = new URLSearchParams({ date: el.dataset.day, hours });
    const reply = await fetch(grid.dataset.playGrid, {
      method: "POST",
      headers: { "X-CSRFToken": grid.dataset.csrf },
      body,
    }).catch(() => null);
    if (reply && reply.ok) el.dataset.hours = hours;
    else paint(el, previous);
  };

  grid.addEventListener("pointerdown", (event) => {
    const el = event.target.closest("button[data-day]");
    if (!el || el.disabled) return;
    cell = el;
    startY = event.clientY;
    base = Number(el.dataset.hours);
    next = base;
    dragged = false;
    el.setPointerCapture(event.pointerId);
  });

  grid.addEventListener("pointermove", (event) => {
    if (!cell) return;
    const steps = Math.round((startY - event.clientY) / STEP_PX);
    if (!steps && !dragged) return;
    dragged = true;
    next = Math.min(24, Math.max(0, base + steps / 2));
    paint(cell, next);
  });

  grid.addEventListener("pointerup", () => {
    if (!cell) return;
    save(cell, dragged ? next : base ? 0 : 1);
    cell = null;
  });

  grid.addEventListener("pointercancel", () => {
    if (cell) paint(cell, base);
    cell = null;
  });

  // keyboard: Enter or Space toggles, since it sends a click with no pointer
  grid.addEventListener("click", (event) => {
    const el = event.target.closest("button[data-day]");
    if (el && event.detail === 0) save(el, Number(el.dataset.hours) ? 0 : 1);
  });
});
