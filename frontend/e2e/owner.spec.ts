import { expect, test } from "@playwright/test";

/** Walks through the owner's whole site. OWNER=email of an owner whose password is "a long password". */
test.skip(!process.env.OWNER, "set OWNER for a copy with prices and an owner");
const PICTURES = process.env.PICTURES;

test("the owner has every page, with prices, signals and a backtest", async ({ page }) => {
  test.setTimeout(400_000);
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  page.on("response", (r) => { if (new URL(r.url()).origin === new URL(page.url()).origin && r.status() >= 400) errors.push(`${r.status()} ${r.url()}`); });
  const picture = async (name: string) => { if (PICTURES) { await page.waitForTimeout(1500); await page.screenshot({ path: `${PICTURES}/${name}.png` }); } };

  await page.route("**/api/sparklines", async (route) => { await page.waitForTimeout(12_000); await route.continue(); }, { times: 1 }); // a slow moment of the server
  await page.goto("/");
  await page.getByLabel("Email").fill(process.env.OWNER!);
  await page.getByLabel("Password").fill("a long password");
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await page.getByRole("button", { name: "I understand" }).click();
  await expect(page.getByRole("heading", { name: "Nifty 50 shares" })).toBeVisible();
  await expect(page.locator("main")).toContainText("₹", { timeout: 10_000 }); // before the day's lines
  await expect(page.locator("main svg path").first()).toBeAttached();
  await picture("owner-market");

  const menu = page.getByRole("navigation").first();
  for (const name of ["Market", "Watchlist", "Signals", "Alerts", "News", "Backtest"]) await expect(menu.getByRole("link", { name, exact: true })).toBeVisible();

  await menu.getByRole("link", { name: "Signals", exact: true }).click();
  await expect(page.locator("main")).toContainText(/Buy|Accumulate|Hold|Reduce|Sell|Avoid/);
  await expect(page.locator("main").getByRole("link", { name: "Tata Consultancy Services" }).first()).toBeVisible();
  await picture("owner-signals");

  await menu.getByRole("link", { name: "Backtest", exact: true }).click();
  await expect(page.locator("main")).toContainText(/after costs|Holding|holding/);
  await picture("owner-backtest");

  await menu.getByRole("link", { name: "Alerts", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Sudden moves today" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Unusual activity" })).toBeVisible();
  await picture("owner-alerts");

  await menu.getByRole("link", { name: "News", exact: true }).click();
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();

  await menu.getByRole("link", { name: "Watchlist", exact: true }).click();
  await expect(page.getByLabel("Add a share")).toBeVisible();
  await expect(page.getByLabel("When").locator("option")).not.toHaveCount(2); // price alerts as well

  for (const path of ["/stock/TCS", "/stock/M%26M", "/stock/NIFTY%2050"]) {
    await page.goto(path);
    await expect(page.locator("main"), path).toContainText(/[₹\d][\d,]*\.\d\d/);
    if (path.endsWith("TCS")) await picture("owner-stock");
  }
  for (const path of ["/lab", "/status", "/about", "/account", "/privacy"]) {
    await page.goto(path);
    await expect(page.getByRole("heading", { level: 1 }).first(), path).toBeVisible();
    await picture(`owner-${path.slice(1)}`);
  }
  await page.goto("/account");
  await expect(page.getByRole("heading", { name: "Your site" })).toBeVisible();

  await page.getByRole("button", { name: "See it as others do" }).click();
  await expect(page.locator("iframe[title*='Closing prices']")).toHaveAttribute("src", /tradingview\.com.*BSE%3AM_M/);
  await page.setViewportSize({ width: 1200, height: 900 });
  for (const share of await page.locator("[aria-labelledby=newest] li h3").all()) expect((await share.boundingBox())!.width).toBeGreaterThan(240);
  await picture("as-others");
  for (const name of ["Signals", "Backtest"]) await expect(menu.getByRole("link", { name, exact: true })).toHaveCount(0);
  for (const path of ["/stock/TCS", "/alerts", "/news", "/watchlist", "/status", "/about", "/account"]) {
    await page.goto(path);
    await expect(page.getByRole("heading", { level: 1 }).first(), path).toBeVisible();
    await page.waitForTimeout(500);
    expect(await page.locator("body").innerText(), path).not.toContain("₹");
  }
  await expect(page.getByText("Delete my account")).toHaveCount(0);
  await page.getByRole("button", { name: "Back to my view" }).click();
  await expect(page.getByRole("heading", { name: "Your site" })).toBeVisible();
  await expect(menu.getByRole("link", { name: "Signals", exact: true })).toBeVisible();
  expect(errors.filter((e) => !e.includes("/api/lag"))).toEqual([]);
});

test("prices also come where a network blocks live connections", async ({ page }) => {
  await page.routeWebSocket("**/ws", (socket) => socket.close());
  await page.goto("/");
  await page.getByLabel("Email").fill(process.env.OWNER!);
  await page.getByLabel("Password").fill("a long password");
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await page.getByRole("button", { name: "I understand" }).click();
  await expect(page.locator("main")).toContainText("₹", { timeout: 20_000 });
  await expect(page.getByText("not answering")).toHaveCount(0);
});
