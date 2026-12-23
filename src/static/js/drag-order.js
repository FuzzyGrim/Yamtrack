// Reorder [data-drag-url] lists by dragging or with data-move buttons, then save.
(() => {
  if (window.mlDragOrder) return;
  window.mlDragOrder = true;
  let dragged = null;
  const row = (e) => e.target.closest?.("[data-drag-url] > [data-id]");

  async function save(box) {
    const body = new FormData();
    for (const el of box.querySelectorAll(":scope > [data-id]")) {
      body.append("ids", el.dataset.id);
    }
    const response = await fetch(box.dataset.dragUrl, {
      method: "POST",
      body,
      headers: { "X-CSRFToken": box.dataset.csrf },
    });
    if (!response.ok) window.alert("The order was not saved.");
  }

  document.addEventListener("dragstart", (e) => {
    dragged = row(e);
  });
  document.addEventListener("dragover", (e) => {
    const over = row(e);
    if (!dragged || !over || over.parentElement !== dragged.parentElement) return;
    e.preventDefault();
    if (over === dragged) return;
    const after = dragged.compareDocumentPosition(over) & Node.DOCUMENT_POSITION_FOLLOWING;
    over[after ? "after" : "before"](dragged);
  });
  document.addEventListener("drop", (e) => {
    if (dragged) e.preventDefault();
  });
  document.addEventListener("dragend", () => {
    if (dragged) save(dragged.parentElement);
    dragged = null;
  });
  document.addEventListener("click", (e) => {
    const button = e.target.closest("[data-move]");
    const item = button && row(e);
    if (!item) return;
    e.preventDefault();
    const up = button.dataset.move === "-1";
    const other = up ? item.previousElementSibling : item.nextElementSibling;
    if (!other?.dataset.id) return;
    other[up ? "before" : "after"](item);
    button.focus();
    save(item.parentElement);
  });
})();
