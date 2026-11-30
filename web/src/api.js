// 后端 API 封装（Vite dev 代理 /api → 127.0.0.1:8010）
async function jget(path) {
  const r = await fetch(path);
  if (!r.ok) throw new Error(await r.text());
  return r.json();
}

async function jpost(path, body) {
  const r = await fetch(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body || {}),
  });
  if (!r.ok) throw new Error(await r.text());
  return r.json();
}

export const api = {
  items: (params) => jget("/api/items?" + new URLSearchParams(params)),
  item: (id) => jget("/api/items/" + encodeURIComponent(id)),
  keywords: () => jget("/api/keywords"),
  addKeyword: (word) => jpost("/api/keywords", { word }),
  deleteKeyword: (word) =>
    fetch("/api/keywords/" + encodeURIComponent(word), { method: "DELETE" }).then((r) => r.json()),
  runs: () => jget("/api/runs"),
  sources: () => jget("/api/sources"),
  run: () => jpost("/api/run", {}),
  scan: () => jget("/api/scan"),
  setScan: (enabled) => jpost("/api/scan", { enabled }),
};
