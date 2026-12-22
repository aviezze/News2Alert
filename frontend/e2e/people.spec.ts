import { expect, type Page, test } from "@playwright/test";

/** Needs a fresh copy with sign-in and the stand-in mailbox:
 * SIGN_IN=true docker compose --env-file demo.env -f docker-compose.yml -f frontend/e2e/mailbox.yml up -d --build */
test.skip(!process.env.PEOPLE, "set PEOPLE=1 for a copy that asks people to sign in");
test.describe.configure({ mode: "serial" });

const PICTURES = process.env.PICTURES;
const MAILBOX = process.env.MAILBOX ?? "http://localhost:9000";
const TELEGRAM = process.env.FAKE_TELEGRAM; // a stand-in for Telegram, where one can press Start
const PASSWORD = "a long password";
const ben = `ben${Date.now()}@example.com`;
let errors: string[] = [];
test.beforeEach(({ page }) => {
  errors = [];
  page.on("pageerror", (e) => errors.push(e.message));
  page.on("response", (r) => { if (new URL(r.url()).origin === new URL(page.url()).origin && (r.status() === 403 || r.status() >= 500)) errors.push(`${r.status()} ${r.url()}`); });
});
test.afterEach(() => expect(errors).toEqual([]));

const ready = (page: Page) => expect(page.getByRole("heading", { level: 2, name: /^(Sign in|Make an account)$/ })).toBeVisible();

async function join(page: Page, email: string) {
  await page.goto("/");
  await ready(page);
  const up = page.getByRole("heading", { name: "Make an account" });
  if (!(await up.isVisible())) await page.getByRole("button", { name: "Make an account" }).click();
  await page.getByLabel("Email").fill(email);
  await page.getByLabel(/^Password/).fill(PASSWORD);
  await page.getByRole("button", { name: "Make account" }).click();
}
async function codeFor(page: Page, email: string): Promise<string> {
  let code = "";
  await expect.poll(async () => {
    const letters: { to: { email: string }[]; textContent: string }[] = await (await page.request.get(MAILBOX)).json();
    return (code = letters.filter((l) => l.to[0]!.email === email).at(-1)?.textContent.match(/\b\d{8}\b/)?.[0] ?? "");
  }).not.toBe("");
  return code;
}
/** Until the code from the letter is typed, the account can see nothing. */
async function prove(page: Page, email: string) {
  await expect(page.getByRole("heading", { name: "Is this address yours?" })).toBeVisible();
  expect((await page.request.get("/api/news")).status()).toBe(403);
  await page.getByLabel("Code").fill("00000000");
  await page.getByRole("button", { name: "Confirm" }).click();
  await expect(page.getByText("That code is wrong or too old.")).toBeVisible();
  await page.getByLabel("Code").fill(await codeFor(page, email));
  await page.getByRole("button", { name: "Confirm" }).click();
}
async function signIn(page: Page, email: string, password = PASSWORD) {
  await page.goto("/");
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password").fill(password);
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
}

test("the first account owns the site and sees prices", async ({ page }) => {
  await page.goto("/");
  await ready(page);
  if (await page.getByText("The first account owns this site.").isVisible()) await join(page, "owner@example.com");
  else await signIn(page, "owner@example.com");
  await page.getByRole("button", { name: "I understand" }).click();
  await expect(page.getByRole("link", { name: "Backtest" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Nifty 50 shares" })).toBeVisible();
  await page.goto("/stock/DMART"); // followed for news alone
  await expect(page.locator("iframe[title*='Avenue Supermarts']")).toBeVisible();
  await expect(page.getByText("Price data unavailable")).toHaveCount(0);
  await page.goto("/account");
  await expect(page.getByRole("heading", { name: "Your site" })).toBeVisible();
});

test("someone else sees the news and never a price or a signal", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByRole("heading", { level: 1, name: "Hear the news that moves shares" })).toBeVisible();
  if (PICTURES) { await page.waitForTimeout(800); await page.screenshot({ path: `${PICTURES}/front.png` }); }
  await join(page, ben);
  await prove(page, ben);
  await page.getByRole("button", { name: "I understand" }).click();
  await expect(page.locator("iframe[title*='Closing prices']")).toHaveAttribute("src", /tradingview\.com.*BSE%3AM_M/);
  if (PICTURES) { await page.waitForTimeout(1200); await page.screenshot({ path: `${PICTURES}/market.png` }); }
  await page.getByLabel("Which shares").selectOption("MIDCAP100");
  await expect(page.getByRole("heading", { name: "Nifty Midcap 100 shares" })).toBeVisible();
  await expect(page.locator("iframe[title*='Closing prices']")).toHaveAttribute("src", /BSE%3APAYTM/);
  await page.getByRole("button", { name: "News", exact: true }).click();
  await expect(page.getByRole("heading", { name: "What the news says" })).toBeVisible();
  for (const name of ["Signals", "Backtest"]) await expect(page.getByRole("link", { name, exact: true })).toHaveCount(0);
  for (const path of ["/", "/stock/INFY", "/stock/PAYTM", "/stock/GVT&D", "/alerts", "/news", "/brief", "/rumours", "/calendar", "/watchlist", "/status", "/about", "/account"]) {
    await page.goto(path);
    await expect(page.getByRole("heading", { level: 1 }).first()).toBeVisible();
    await page.waitForTimeout(300);
    expect(await page.locator("body").innerText()).not.toContain("₹");
  }
  await page.goto("/stock/INFY");
  await expect(page.locator("iframe[title*='Infosys']")).toHaveAttribute("src", /tradingview\.com.*BSE%3AINFY/);
  await page.getByLabel(/^Your question/).fill("What is new at Infosys?");
  await page.getByRole("button", { name: "Ask" }).click();
  await expect(page.getByText(/questions? left today/)).toBeVisible({ timeout: 30_000 });
  await page.goto("/stock?tvwidgetsymbol=BSE%3AM_M"); // a click in TradingView's table
  await expect(page.getByRole("heading", { level: 1, name: "Mahindra & Mahindra" })).toBeVisible();
});

test("they keep their own watchlist and connect their own Telegram", async ({ page }) => {
  await signIn(page, ben);
  await page.getByRole("button", { name: "I understand" }).click();
  await page.getByRole("link", { name: "Watchlist" }).click();
  await page.getByLabel("Add a share").selectOption("TCS");
  await expect(page.getByRole("link", { name: "Tata Consultancy Services" }).first()).toBeVisible();
  await expect(page.getByLabel("When").locator("option")).toHaveCount(2); // news only, nothing on prices
  await page.getByRole("link", { name: "Account" }).click();
  if (!TELEGRAM) return;
  await page.route("https://t.me/**", (r) => r.fulfill({ body: "Telegram" }));
  await page.context().route("https://t.me/**", (r) => r.fulfill({ body: "Telegram" }));
  await page.getByRole("button", { name: "Connect Telegram" }).click();
  const link = await page.getByRole("link", { name: "open it here" }).getAttribute("href");
  await page.request.get(`${TELEGRAM}/press/${link!.split("start=")[1]}`);
  await expect(page.getByText("Connected to Ben")).toBeVisible({ timeout: 15_000 });
  if (PICTURES) await page.screenshot({ path: `${PICTURES}/account.png` });
  await page.getByRole("button", { name: "Send a test" }).click();
  await expect.poll(async () => JSON.stringify(await (await page.request.get(TELEGRAM)).json()), { timeout: 15_000 }).toContain("This is a test");
  await page.getByRole("button", { name: "Pause alerts" }).click();
  await expect(page.getByText("alerts are paused")).toBeVisible();
});

test("they change their password, sign out, and delete the account", async ({ page }) => {
  await signIn(page, ben);
  await page.getByRole("button", { name: "I understand" }).click();
  await page.goto("/account");
  await page.getByLabel("Present password").fill(PASSWORD);
  await page.getByLabel(/^New password/).fill("another long password");
  await page.getByRole("button", { name: "Change password" }).click();
  await expect(page.getByText("Your password is changed")).toBeVisible();
  await page.getByRole("button", { name: "Sign out" }).click();
  await expect(page.getByRole("heading", { name: "Sign in" })).toBeVisible();
  await signIn(page, ben);
  await expect(page.locator("form [role=alert]")).toContainText("wrong");
  await signIn(page, ben, "another long password");
  await expect(page.getByRole("heading", { name: "Nifty 50 shares" })).toBeVisible();
  await page.goto("/account");
  await page.getByText("Delete my account").first().click();
  await page.getByLabel("Your password").fill("another long password");
  await page.getByRole("button", { name: "Delete my account" }).click();
  await expect(page.getByRole("heading", { name: "Sign in" })).toBeVisible();
});

test("every page fits a phone", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/");
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
  const fits = () => page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth);
  expect(await fits()).toBe(true);
  if (PICTURES) await page.screenshot({ path: `${PICTURES}/phone.png` });
  await page.goto("/privacy"); // open to people without an account, and then without the menu
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
  await expect(page.getByRole("navigation")).toHaveCount(0);
  await page.goto("/");
  const phone = `phone${Date.now()}@example.com`;
  await join(page, phone);
  await prove(page, phone);
  await page.getByRole("button", { name: "I understand" }).click();
  for (const path of ["/", "/stock/INFY", "/alerts", "/news", "/brief", "/rumours", "/calendar", "/watchlist", "/account", "/about", "/privacy"]) {
    await page.goto(path);
    await expect(page.getByRole("heading", { level: 1 }).first()).toBeVisible();
    expect(await fits(), path).toBe(true);
  }
});
