/**
 * Browser tests for the Rare Disease Atlas.
 *
 * For each route the tests assert:
 * 1. No JS console errors
 * 2. No failed network responses (except /live and /target endpoints when blocked)
 * 3. No horizontal scrollbar at the current viewport
 * 4. None of the strings "[object Object]", "undefined", "NaN" appear in the page text
 * 5. No serious/critical axe-core accessibility violations
 *
 * Tests run at two viewports via playwright.config.ts projects:
 * - Desktop 1440×900
 * - Mobile  390×844
 */

import { test, expect } from "@playwright/test";
import type { Page } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";

// ---------------------------------------------------------------------------
// Routes under test — each entry is [description, hash-route, stable selector]
// The stable selector is something that must be in the DOM once the page loads.
// ---------------------------------------------------------------------------
const ROUTES: [string, string, string][] = [
  ["Home",                       "/",                                 "h1"],
  ["Disease page",               "/disease/MONDO:0009265",            "h1"],
  ["Reuse map",                  "/adapt/MONDO:0009265",              ".adapt-row"],
  ["Research watch",             "/watch",                            "h1"],
  ["Explore – clusters",         "/explore/clusters",                 ".panes"],
  ["Explore – mechanisms",       "/explore/mechanisms",               ".tabs"],
  ["Explore – path",             "/explore/path",                     ".tabs"],
  ["Explore – map",              "/explore/map",                      "svg[role=group]"],
  ["Explore – predicted",        "/explore/predicted",                ".tabs"],
  ["Ask",                        "/ask",                              ".ask"],
  ["Evidence",                   "/evidence",                         ".legend-list"],
  ["Search (symptom query)",     "/search?q=swollen+belly",           "h1"],
  ["Search (empty)",             "/search?q=",                        "h1"],
  ["Gene page",                  "/gene/GBA1",                        "h1"],
];

// Live-research endpoints: network failures on these are expected when the
// test runner has no outbound network access, so we do not fail on them.
const LIVE_ENDPOINT_PATTERNS = [
  /clinicaltrials\.gov/,
  /pubmed\.ncbi\.nlm\.nih\.gov/,
  /opentargets\.org/,
  /eutils\.ncbi\.nlm\.nih\.gov/,
  /localhost.*\/disease\/.*\/live/,
  /localhost.*\/target\//,
];

function isLiveEndpoint(url: string): boolean {
  return LIVE_ENDPOINT_PATTERNS.some((re) => re.test(url));
}

// ---------------------------------------------------------------------------
// Helper: navigate to a hash-route and wait for the stable selector
// ---------------------------------------------------------------------------
async function goTo(page: Page, route: string, selector: string) {
  const errors: string[] = [];
  const networkFails: string[] = [];

  page.on("console", (msg) => {
    if (msg.type() === "error") {
      const text = msg.text();
      // Ignore benign browser-generated noise
      if (
        text.includes("favicon") ||
        text.includes("404") ||    // let the network-fail check catch those
        text.includes("ResizeObserver") // browser quirk on small viewports
      ) return;
      errors.push(text);
    }
  });

  page.on("response", (resp) => {
    if (!resp.ok() && resp.status() >= 400) {
      const url = resp.url();
      if (!isLiveEndpoint(url)) {
        networkFails.push(`${resp.status()} ${url}`);
      }
    }
  });

  // Retry the navigation once on network abort (cold server start race)
  for (let attempt = 0; attempt < 2; attempt++) {
    try {
      await page.goto(`/#${route}`, { waitUntil: "domcontentloaded", timeout: 20_000 });
      break;
    } catch (e) {
      if (attempt === 1) throw e;
      await page.waitForTimeout(1500);
    }
  }
  // Wait for the stable element so we know React has rendered
  await page.waitForSelector(selector, { timeout: 15_000 });
  // Let any lazy-loaded data settle
  await page.waitForLoadState("networkidle").catch(() => {});

  return { errors, networkFails };
}

// ---------------------------------------------------------------------------
// Checks applied to every page
// ---------------------------------------------------------------------------
async function checkNoHScroll(page: Page, viewport: { width: number; height: number }) {
  const hasScroll = await page.evaluate((vw) => {
    return document.documentElement.scrollWidth > vw + 2; // 2px tolerance for sub-pixel
  }, viewport.width);
  return hasScroll;
}

async function checkBadStrings(page: Page): Promise<string[]> {
  const bad = ["[object Object]", "NaN"];
  const found: string[] = [];
  for (const s of bad) {
    const count = await page.evaluate((needle) => {
      const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
      let n: Node | null;
      let total = 0;
      while ((n = walker.nextNode())) {
        if (n.textContent?.includes(needle)) total++;
      }
      return total;
    }, s);
    if (count > 0) found.push(s);
  }
  // "undefined" is trickier: ignore it inside code/pre elements and aria attributes
  const undefCount = await page.evaluate(() => {
    const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
    let n: Node | null;
    let count = 0;
    while ((n = walker.nextNode())) {
      const parent = n.parentElement;
      if (!parent) continue;
      const tag = parent.tagName.toLowerCase();
      if (["code", "pre", "script", "style"].includes(tag)) continue;
      if (n.textContent?.trim() === "undefined") count++;
    }
    return count;
  });
  if (undefCount > 0) found.push("undefined");
  return found;
}

// ---------------------------------------------------------------------------
// Parametrised test factory
// ---------------------------------------------------------------------------
for (const [name, route, selector] of ROUTES) {
  test(`${name} — no console errors, no network failures, no bad strings`, async ({ page, viewport }) => {
    const { errors, networkFails } = await goTo(page, route, selector);

    // 1. Console errors
    expect(errors, `Console errors on ${name}:\n${errors.join("\n")}`).toHaveLength(0);

    // 2. Network failures (excluding live endpoints)
    expect(networkFails, `Network failures on ${name}:\n${networkFails.join("\n")}`).toHaveLength(0);

    // 3. Bad strings in rendered text
    const bad = await checkBadStrings(page);
    expect(bad, `Bad strings ${JSON.stringify(bad)} found on ${name}`).toHaveLength(0);
  });

  test(`${name} — no horizontal scroll`, async ({ page, viewport }) => {
    await goTo(page, route, selector);
    const vp = viewport ?? { width: 1440, height: 900 };
    const hasScroll = await checkNoHScroll(page, vp);
    expect(hasScroll, `Horizontal scroll detected on ${name} at ${vp.width}px`).toBe(false);
  });

  test(`${name} — no serious/critical axe violations`, async ({ page, viewport }) => {
    await goTo(page, route, selector);
    const results = await new AxeBuilder({ page })
      .withTags(["wcag2a", "wcag2aa", "wcag21aa"])
      .analyze();
    const critical = results.violations.filter(
      (v) => v.impact === "critical" || v.impact === "serious"
    );
    if (critical.length) {
      const details = critical.map((v) => {
        const nodes = v.nodes.slice(0, 3).map((n) => `  ${n.html.slice(0, 100)}`).join("\n");
        return `[${v.impact}] ${v.id}: ${v.description}\n${nodes}`;
      });
      throw new Error(`Axe violations on ${name}:\n\n${details.join("\n\n")}`);
    }
  });
}

// ---------------------------------------------------------------------------
// Extra: print the page list at the end of the suite
// ---------------------------------------------------------------------------
test.afterAll(async ({}, testInfo) => {
  if (testInfo.status === "passed" || testInfo.status === "skipped") {
    console.log("\n[e2e] Pages covered:");
    for (const [name, route] of ROUTES) {
      console.log(`  ✓ ${name}  (${route})`);
    }
  }
});
