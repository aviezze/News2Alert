import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, test, vi } from "vitest";
import { AsOthers, AsOthersBar } from "@/components/AsOthers";
import { ConfirmEmail, SignIn } from "@/components/SignIn";
import { Stories } from "@/components/StoryList";
import { chartSymbol, NOBODY, wants } from "@/lib/people";
import { initial, reduce } from "@/lib/store";
import type { Desk, Story } from "@/lib/types";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

const story: Story = { id: "TCS:a", symbol: "TCS", severity: "HIGH", direction: -1, title: "TCS profit misses estimates", url: "https://example.com/a", label: "Business Standard", published_at: "2026-12-22T05:00:00Z", at: "2026-12-22T05:01:00Z", reasons: ["Results are below what was expected."] };
const desk: Desk = { watchlist: ["INFY"], rules: [], phone: { shocks_from: "MEDIUM", only_watchlist: false, brief: true }, chat: null, bot: null, bot_problem: "", email: false };

test("a news alert pops up only for those who want it", () => {
  expect(wants(desk, story)).toBe(true);
  expect(wants({ ...desk, phone: { shocks_from: "CRITICAL", only_watchlist: false, brief: true } }, story)).toBe(false);
  expect(wants({ ...desk, phone: { shocks_from: "LOW", only_watchlist: true, brief: true } }, story)).toBe(false);
  expect(wants({ ...desk, phone: { shocks_from: "OFF", only_watchlist: false, brief: true } }, story)).toBe(false);
  expect(wants(null, story)).toBe(false);
});
test("a news alert that arrives is kept, shown and can be closed", () => {
  expect(initial.storiesLoaded).toBe(false); // the page must not say "no alerts" before it has asked
  expect(reduce(initial, { type: "stories", stories: [] }).storiesLoaded).toBe(true);
  const next = reduce(initial, { type: "shocks", items: [], alert: false, stories: [story] });
  expect(next.told).toEqual([story]);
  const closed = reduce(next, { type: "dismiss", id: story.id });
  expect(closed.told).toEqual([]);
  expect(closed.stories[story.id]).toEqual(story);
});
test("a story says how it reads in words, and links to its source safely", () => {
  render(<Stories stories={[story]} names={{ TCS: "Tata Consultancy Services" }} />);
  expect(screen.getByText("Reads bad")).toBeTruthy();
  expect(screen.getByRole("link", { name: story.title }).getAttribute("rel")).toContain("noopener");
});
test("chart symbols follow TradingView's spelling", () => {
  expect(["TCS", "M&M", "BAJAJ-AUTO"].map(chartSymbol)).toEqual(["BSE:TCS", "BSE:M_M", "BSE:BAJAJ_AUTO"]);
});

const me = { ...NOBODY, needed: true, owner: false };
test("a forgotten password leads to a code and a new password", async () => {
  const sent: [string, unknown][] = [];
  vi.stubGlobal("fetch", async (url: string, init: RequestInit) => {
    sent.push([new URL(url).pathname, JSON.parse(String(init.body))]);
    return new Response(JSON.stringify(sent.length === 1 ? { minutes: 15 } : { detail: "That code is wrong or too old." }), { status: sent.length === 1 ? 200 : 400 });
  });
  const user = userEvent.setup();
  render(<SignIn me={me} />);
  await user.click(screen.getByRole("button", { name: "Forgot password" }));
  await user.type(screen.getByLabelText("Email"), "ana@example.com");
  await user.click(screen.getByRole("button", { name: "Send me a code" }));
  await user.type(await screen.findByLabelText("Code"), "12345678");
  await user.type(screen.getByLabelText(/Password, at least 10/), "a new password");
  await user.click(screen.getByRole("button", { name: "Save and sign in" }));
  expect((await screen.findByRole("alert")).textContent).toMatch(/wrong or too old/);
  expect(sent).toEqual([["/api/auth/forgot", { email: "ana@example.com" }], ["/api/auth/reset", { email: "ana@example.com", code: "12345678", password: "a new password" }]]);
});
test("without email, a new account is made with Google and never with a typed address", async () => {
  const user = userEvent.setup();
  render(<SignIn me={{ ...me, google: true, mail: false }} />);
  await user.click(screen.getByRole("button", { name: "Make an account" }));
  expect(screen.getByRole("link", { name: "Continue with Google" }).getAttribute("href")).toMatch(/\/api\/auth\/google$/);
  expect(screen.queryByLabelText("Email")).toBeNull();
  expect(screen.getByText(/18 or older/)).toBeTruthy();
});
test("a site that cannot check addresses takes no new accounts and says why", async () => {
  const user = userEvent.setup();
  render(<SignIn me={{ ...me, google: false, mail: false }} />);
  await user.click(screen.getByRole("button", { name: "Make an account" }));
  expect(screen.getByText(/cannot check email addresses/)).toBeTruthy();
  expect(screen.queryByLabelText("Email")).toBeNull();
  expect(screen.queryByRole("button", { name: "Make account" })).toBeNull();
});
test("an address that nobody has shown to be theirs is proven with a code or with Google", async () => {
  const sent: [string, unknown][] = [];
  vi.stubGlobal("fetch", async (url: string, init: RequestInit) => { sent.push([new URL(url).pathname, JSON.parse(String(init.body ?? "{}"))]); return new Response(JSON.stringify({ detail: "That code is wrong or too old." }), { status: 400 }); });
  const user = userEvent.setup();
  render(<ConfirmEmail me={{ ...me, email: "ben@example.com", confirmed: false, google: true, mail: true }} />);
  expect(screen.getByRole("link", { name: "Continue with Google" })).toBeTruthy();
  await user.type(screen.getByLabelText("Code"), "12345678");
  await user.click(screen.getByRole("button", { name: "Confirm" }));
  expect(await screen.findByText(/wrong or too old/)).toBeTruthy();
  expect(sent).toEqual([["/api/auth/confirm", { code: "12345678" }]]);
  cleanup();
  render(<ConfirmEmail me={{ ...me, email: "ben@example.com", confirmed: false, google: true, mail: false }} />);
  expect(screen.queryByLabelText("Code")).toBeNull();
  expect(screen.getByText(/ben@example.com/)).toBeTruthy();
});
test("a site without an owner says so to people outside", () => {
  render(<SignIn me={{ ...me, first: true, ready: false }} />);
  expect(screen.getByText(/not ready yet/)).toBeTruthy();
  expect(screen.queryByRole("button")).toBeNull();
});
test("the link from the installer lets the owner make the first account on a server", async () => {
  const sent: unknown[] = [];
  vi.stubGlobal("fetch", async (_: string, init: RequestInit) => { sent.push(JSON.parse(String(init.body))); return new Response(JSON.stringify({ detail: "stop here" }), { status: 400 }); });
  history.replaceState(null, "", "/#owner=abc-123");
  const user = userEvent.setup();
  render(<SignIn me={{ ...me, first: true, ready: false }} />);
  await user.type(await screen.findByLabelText("Email"), "ana@example.com");
  await user.type(screen.getByLabelText(/Password, at least 10/), "a new password");
  await user.click(screen.getByRole("button", { name: "Make account" }));
  await screen.findByRole("alert");
  expect(sent).toEqual([{ email: "ana@example.com", password: "a new password", owner_code: "abc-123" }]);
  history.replaceState(null, "", "/");
});
test("the owner can look at the site as other people do, and back", async () => {
  const opened: string[] = [];
  vi.stubGlobal("location", { assign: (path: string) => opened.push(path) });
  const user = userEvent.setup();
  render(<AsOthers />);
  await user.click(screen.getByRole("button", { name: "See it as others do" }));
  expect(document.cookie).toContain("news2alert-as-others=1");
  cleanup();
  render(<AsOthersBar />);
  await user.click(screen.getByRole("button", { name: "Back to my view" }));
  expect(document.cookie).not.toContain("news2alert-as-others");
  expect(opened).toEqual(["/", "/account"]);
});
