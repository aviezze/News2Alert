import { expect, type Page, test } from "@playwright/test";

const PICTURES = process.env.PICTURES; // a folder for the README's pictures

async function start(page: Page, path = "/") {
  await page.goto(path);
  await page.getByRole("button", { name: "I understand" }).click();
}

let errors: string[] = [];
test.beforeEach(({ page }) => {
  errors = [];
  page.on("pageerror", (e) => errors.push(e.message));
});
test.afterEach(() => expect(errors).toEqual([]));

test("the disclaimer is accepted once, and DEMO is plainly marked", async ({ page }) => {
  await start(page);
  await expect(page.getByText(/DEMO/).first()).toBeVisible();
  await page.reload();
  await expect(page.getByRole("heading", { name: "Nifty 50 shares" })).toBeVisible();
  await expect(page.getByRole("dialog")).toHaveCount(0);
  await expect(page.getByText("Not SEBI-registered").first()).toBeVisible();
});

test("prices move without a reload", async ({ page }) => {
  await start(page);
  const time = page.locator(".text-straw").first();
  await expect(time).toHaveText(/\d\d:\d\d/);
  const before = await time.textContent();
  await expect.poll(() => time.textContent(), { timeout: 30_000 }).not.toBe(before);
  await expect(page.getByRole("heading", { name: "Top gainers" })).toBeVisible();
  if (PICTURES) await page.screenshot({ path: `${PICTURES}/market.png` });
});

test("a share page shows its price, news and disclaimer", async ({ page }) => {
  await start(page, "/stock/INFY");
  await expect(page.getByRole("heading", { level: 1, name: "Infosys" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "News", exact: true })).toBeVisible();
  await expect(page.getByText(/^₹[\d,]+\.\d\d$/).first()).toBeVisible();
});

test("the watchlist and an alert can be set, ring and be removed", async ({ page }) => {
  await start(page, "/watchlist");
  const tile = page.getByRole("link", { name: /Tata Consultancy/ }).first();
  if (!(await page.getByLabel("Add a share").locator("option[value=TCS]").count())) test.skip(true, "already on the list");
  await page.getByLabel("Add a share").selectOption("TCS");
  await expect(tile).toBeVisible();
  await page.getByLabel("Share", { exact: true }).selectOption("TCS");
  await page.getByLabel("Price in rupees").fill("1");
  await page.getByRole("button", { name: "Add alert" }).click();
  await expect(page.getByText(/above your ₹1.00/).first()).toBeVisible({ timeout: 25_000 });
  if (PICTURES) await page.screenshot({ path: `${PICTURES}/watchlist.png` });
  await page.getByRole("button", { name: "Close" }).first().click();
  await page.getByRole("button", { name: /Remove the alert/ }).first().click();
  await expect(page.getByRole("button", { name: /Remove the alert/ })).toHaveCount(0);
});

test("a sudden move appears on the Alerts page", async ({ page }) => {
  test.setTimeout(200_000); // the replayed day has its fall after 90 minutes of trading
  await start(page, "/alerts");
  await expect(page.getByText(/Infosys fell/).first()).toBeVisible({ timeout: 180_000 });
  if (PICTURES) await page.screenshot({ path: `${PICTURES}/alerts.png` });
});

for (const [path, title] of [["/signals", "Signals"], ["/backtest", "Backtest"], ["/news", "News"], ["/lab", "Lag Lab"], ["/about", "How it works"], ["/status", "Data sources"]] as const) {
  test(`${title} opens and fits a phone`, async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 844 });
    await start(page, path);
    await expect(page.getByRole("heading", { level: 1 }).first()).toHaveText(new RegExp(title));
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
  });
}
