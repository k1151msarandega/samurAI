/** Quick axe scan of every route against a running server.  BASE=http://localhost:8788 node web/scripts/axe-scan.mjs */
import { chromium } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
const BASE = process.env.BASE || "http://localhost:8788";
const ROUTES = ["/#/", "/#/explore/clusters", "/#/explore/mechanisms", "/#/explore/path", "/#/explore/predicted", "/#/ask", "/#/evidence", "/#/disease/MONDO:0009265", "/#/search?q=gaucher", "/#/search?q=", "/#/gene/GBA1"];
const browser = await chromium.launch();
const page = await (await browser.newContext({ viewport: { width: 1440, height: 900 } })).newPage();
for (const route of ROUTES) {
  await page.goto(BASE + route, { waitUntil: "networkidle" });
  await page.waitForTimeout(500);
  const r = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21aa"]).analyze();
  const bad = r.violations.filter((v) => v.impact === "critical" || v.impact === "serious");
  if (!bad.length) { console.log(`OK ${route}`); continue; }
  console.log(`\n=== ${route} ===`);
  for (const v of bad) { console.log(`  [${v.impact}] ${v.id}: ${v.description}`); for (const n of v.nodes.slice(0, 2)) console.log(`    ${n.html.slice(0, 120)}`); }
}
await browser.close();
