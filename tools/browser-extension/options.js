const api = globalThis.browser ?? globalThis.chrome;
const input = document.getElementById("server");

api.storage.local.get("server").then(({ server }) => (input.value = server ?? ""));
input.addEventListener("change", async () => {
  await api.storage.local.set({ server: input.value.trim() });
  document.getElementById("saved").textContent = "Saved.";
});
