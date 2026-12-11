/** Ask page with the chat API stubbed: cards, answer controls, accessibility. No AI keys or network needed. */
import { test, expect } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";

const CARDS = [
  { kind: "trial", nct: "NCT01234567", title: "A study of something", status: "RECRUITING", phase: "PHASE2", countries: ["Kenya", "Zimbabwe"], url: "https://clinicaltrials.gov/study/NCT01234567", upcoming: false, source: "ClinicalTrials.gov, live" },
  { kind: "connection", disease: "Gaucher disease", id: "MONDO:0018150", evidence_type: "curated", confidence: 0.82, why: "Same gene, different variants." },
  { kind: "bridge", from: "Fabry disease", to: "Pompe disease", similarity: 0.41, evidence_type: "inferred" },
];

test("Ask shows tool-built cards and rewrites an answer", async ({ page }) => {
  const bodies: any[] = [];
  await page.route("**/api/chat/status", (r) => r.fulfill({ json: { providers: ["watsonx"], hint: "" } }));
  await page.route("**/api/chat", async (r) => {
    const b = r.request().postDataJSON(); bodies.push(b);
    await r.fulfill({ json: b.transform ? { answer: "Short words.", how: "stub (simpler)", tools: [], cards: [] } : { answer: "Here is what I found.", how: "stub", tools: ["search_live_trials"], cards: CARDS } });
  });
  await page.goto("/#/ask");
  await page.getByRole("button", { name: /Are there active trials/ }).click();
  await expect(page.getByText("Here is what I found.")).toBeVisible();
  await expect(page.getByText("NCT01234567")).toBeVisible();
  await expect(page.getByRole("link", { name: /Open on ClinicalTrials.gov/ })).toHaveAttribute("href", "https://clinicaltrials.gov/study/NCT01234567");
  await expect(page.getByText("Fabry disease ↔ Pompe disease")).toBeVisible();
  await expect(page.getByText("curated", { exact: true })).toBeVisible();

  await page.getByRole("button", { name: "Simpler", exact: true }).click();
  await expect(page.getByText("Short words.")).toBeVisible();
  expect(bodies[1].transform).toEqual({ kind: "simpler" });
  expect(bodies[1].messages.at(-1)).toEqual({ role: "assistant", content: "Here is what I found." });

  await page.getByLabel("Translate this answer").first().selectOption("es");
  await expect.poll(() => bodies.length).toBe(3);
  expect(bodies[2].transform).toEqual({ kind: "translate", language: "es" });

  const bad = (await new AxeBuilder({ page }).analyze()).violations.filter((v) => v.impact === "serious" || v.impact === "critical");
  expect(bad, JSON.stringify(bad.map((v) => v.id))).toEqual([]);
});

test("Ask survives a failed rewrite without losing the answer", async ({ page }) => {
  await page.route("**/api/chat/status", (r) => r.fulfill({ json: { providers: [], hint: "" } }));
  await page.route("**/api/chat", (r) => r.request().postDataJSON().transform ? r.fulfill({ status: 500, json: { detail: "boom" } }) : r.fulfill({ json: { answer: "Original answer.", how: "stub", tools: [], cards: [] } }));
  await page.goto("/#/ask");
  await page.getByRole("button", { name: /Which diseases bridge/ }).click();
  await page.getByRole("button", { name: "More detail" }).click();
  await expect(page.getByText(/couldn't rewrite that just now/)).toBeVisible();
  await expect(page.getByText("Original answer.")).toBeVisible();
});

test("Voice controls are hidden, not broken, when the browser has no speech support", async ({ page }) => {
  await page.addInitScript(() => { delete (window as any).speechSynthesis; delete (window as any).SpeechRecognition; delete (window as any).webkitSpeechRecognition; });
  await page.route("**/api/chat/status", (r) => r.fulfill({ json: { providers: [], hint: "" } }));
  await page.route("**/api/chat", (r) => r.fulfill({ json: { answer: "Hello.", how: "stub", tools: [], cards: [] } }));
  const errors: string[] = []; page.on("pageerror", (e) => errors.push(String(e)));
  await page.goto("/#/ask");
  await page.getByRole("button", { name: /Which diseases bridge/ }).click();
  await expect(page.getByText("Hello.")).toBeVisible();
  await expect(page.getByRole("button", { name: "Read aloud" })).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Dictate" })).toHaveCount(0);
  await expect(page.getByLabel("Reading speed")).toHaveCount(0);
  expect(errors).toEqual([]);
});

test("Reading level and language are sent with the question and remembered", async ({ page }) => {
  const bodies: any[] = [];
  await page.route("**/api/chat/status", (r) => r.fulfill({ json: { providers: ["watsonx"], hint: "" } }));
  await page.route("**/api/chat", (r) => { bodies.push(r.request().postDataJSON()); return r.fulfill({ json: { answer: "Hola.", how: "stub", tools: [], cards: [] } }); });
  await page.goto("/#/ask");
  await page.getByLabel("Reading level").selectOption("clinical");
  await page.getByLabel("Answer in").selectOption("es");
  await page.getByRole("button", { name: /Which diseases bridge/ }).click();
  await expect(page.getByText("Hola.")).toBeVisible();
  expect(bodies[0].reading_level).toBe("clinical"); expect(bodies[0].language).toBe("es");
  await page.reload();
  await expect(page.getByLabel("Reading level")).toHaveValue("clinical");
});
