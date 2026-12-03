// Drive the running Jobhunter Electron app over CDP (port 9333). Needs Node 22+ (global WebSocket).
// Usage: node jh_cdp.mjs shot <out.png> | eval "<js expr>" | size <w> <h>
const [cmd, a1, a2] = process.argv.slice(2);
const pages = await (await fetch("http://127.0.0.1:9333/json")).json();
const page = pages.find((p) => p.type === "page" && p.title === "Jobhunter");
if (!page) { console.error("no Jobhunter page"); process.exit(1); }
const ws = new WebSocket(page.webSocketDebuggerUrl);
let id = 0;
const pending = new Map();
ws.onmessage = (m) => { const d = JSON.parse(m.data); if (pending.has(d.id)) { pending.get(d.id)(d); pending.delete(d.id); } };
await new Promise((r) => (ws.onopen = r));
const send = (method, params = {}) => new Promise((r) => { const i = ++id; pending.set(i, r); ws.send(JSON.stringify({ id: i, method, params })); });
if (cmd === "shot") {
  const r = await send("Page.captureScreenshot", { format: "png" });
  (await import("node:fs")).writeFileSync(a1, Buffer.from(r.result.data, "base64"));
  console.log(a1);
} else if (cmd === "eval") {
  const r = await send("Runtime.evaluate", { expression: a1, awaitPromise: true, returnByValue: true });
  console.log(JSON.stringify(r.result?.result?.value ?? r.result, null, 0).slice(0, 4000));
} else if (cmd === "size") {
  await send("Emulation.setDeviceMetricsOverride", { width: +a1, height: +a2, deviceScaleFactor: 1, mobile: false });
  console.log("ok");
}
ws.close();
process.exit(0);
