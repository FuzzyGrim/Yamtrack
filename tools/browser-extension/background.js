// Open your MediaLedger search with the title of the current tab.
const api = globalThis.browser ?? globalThis.chrome;

api.action.onClicked.addListener(async (tab) => {
  const { server } = await api.storage.local.get("server");
  if (!server) return api.runtime.openOptionsPage();
  const query = new URLSearchParams({ title: tab.title ?? "" });
  api.tabs.create({ url: server.replace(/\/+$/, "") + "/share?" + query });
});
