import json, os
from playwright.sync_api import sync_playwright
os.makedirs("probe-out", exist_ok=True)
JS = """() => {
  const out = [];
  const w = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  while (w.nextNode()) {
    const t = w.currentNode.textContent.trim();
    if (!/spot price/i.test(t) || t.length > 200) continue;
    const e = w.currentNode.parentElement;
    if (/SCRIPT|STYLE/.test(e.tagName)) continue;
    const r = e.getBoundingClientRect();
    const chain = []; let n = e;
    for (let i = 0; n && i < 7; i++, n = n.parentElement) {
      const b = n.getBoundingClientRect();
      chain.push(`${n.tagName}#${n.id}.${n.className}[${[b.x,b.y,b.width,b.height].map(Math.round)}]`);
    }
    out.push({t, visible: e.checkVisibility(), box: [r.x,r.y,r.width,r.height].map(Math.round), chain});
  }
  const tables = [...document.querySelectorAll('table')].map(t => {
    const b = t.getBoundingClientRect();
    return {id: t.id, cls: t.className, visible: t.checkVisibility(), box: [b.x,b.y,b.width,b.height].map(Math.round),
            rows: t.rows.length, text: t.innerText.slice(0, 300)};
  });
  return {title: document.title, url: location.href, height: document.body.scrollHeight, out, tables};
}"""
with sync_playwright() as p:
    b = p.chromium.launch()
    page = b.new_page(viewport={"width": 1280, "height": 1800})
    page.goto("https://www.dramexchange.com/", wait_until="domcontentloaded", timeout=60000)
    page.wait_for_timeout(8000)
    json.dump(page.evaluate(JS), open("probe-out/dom.json", "w"), indent=1, ensure_ascii=False)
    open("probe-out/page.html", "w").write(page.content())
    page.screenshot(path="probe-out/viewport.png")
    page.screenshot(path="probe-out/full.png", full_page=True)
    jpg = page.screenshot(type="jpeg", quality=55)
    b.close()
import base64
print("DOMSTART"); print(open("probe-out/dom.json").read()); print("DOMEND")
e = base64.b64encode(jpg).decode()
for i in range(0, len(e), 4000): print("JPG:" + e[i:i+4000])
