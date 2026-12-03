// Open ONE job's Review page in the running Jobhunter app (CDP 9333) by its job id and screenshot it.
// Usage: node22 jh_review_id.mjs "<company search text>" "<title regex or ''>" <out.png> <job_id> [apply]
// Rows carry data-job-id, so the job id picks the exact row (company/title search alone picks the first similar row).
const [query, titleRe, out, jobId, tab] = process.argv.slice(2);
const pages = await (await fetch("http://127.0.0.1:9333/json")).json();
const page = pages.find((p) => p.type === "page" && p.title === "Jobhunter");
const ws = new WebSocket(page.webSocketDebuggerUrl);
let id = 0; const pending = new Map();
ws.onmessage = (m) => { const d = JSON.parse(m.data); if (pending.has(d.id)) { pending.get(d.id)(d); pending.delete(d.id); } };
await new Promise((r) => (ws.onopen = r));
const send = (method, params = {}) => new Promise((r) => { const i = ++id; pending.set(i, r); ws.send(JSON.stringify({ id: i, method, params })); });
const ev = async (expr) => (await send("Runtime.evaluate", { expression: expr, awaitPromise: true, returnByValue: true })).result?.result?.value;
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
await send("Emulation.setDeviceMetricsOverride", { width: 1440, height: 900, deviceScaleFactor: 1, mobile: false });
await ev(`[...document.querySelectorAll('nav a, nav button')].find(e=>/^Jobs/.test(e.textContent.trim()))?.click()`);
await sleep(800);
await ev(`(()=>{const i=document.querySelector('input[placeholder*="Company"]'); const s=Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set; s.call(i, ${JSON.stringify(query)}); i.dispatchEvent(new Event('input',{bubbles:true})); return !!i})()`);
await sleep(800);
const sel = JSON.stringify(`[data-job-id="${jobId || ""}"]`);
const clicked = await ev(`(()=>{const re=new RegExp(${JSON.stringify(titleRe || ".")},'i'); const r=(${JSON.stringify(jobId || "")} && document.querySelector(${sel}))||[...document.querySelectorAll('tbody tr')].find(t=>re.test(t.textContent)); if(!r) return 'no row'; r.click(); r.dispatchEvent(new MouseEvent('dblclick',{bubbles:true})); return 'ok'})()`);
await sleep(3500);
if (tab === "apply") { await ev(`[...document.querySelectorAll("[role=tab], button")].find(e=>e.textContent.trim()==="Apply")?.click()`); await sleep(2500); }
const head = await ev(`(document.querySelector('main h1, main h2')?.textContent||'') + ' | ' + ([...document.querySelectorAll('select, [role=combobox]')].map(e=>e.textContent||e.value).find(t=>/Version/.test(t))||'')`);
const r = await send("Page.captureScreenshot", { format: "png" });
(await import("node:fs")).writeFileSync(out, Buffer.from(r.result.data, "base64"));
console.log(clicked, "|", head, "|", out);
ws.close(); process.exit(0);
