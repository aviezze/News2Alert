import { act, cleanup, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { AskBox } from "@/components/AskBox";
import { BriefDesk } from "@/components/BriefDesk";
import { CalendarDesk } from "@/components/CalendarDesk";
import { RumoursDesk } from "@/components/RumoursDesk";
import type { Brief, DateEvent, Rumour } from "@/lib/types";

const instruments = [{ symbol: "TCS", name: "Tata Consultancy Services", kind: "equity" }, { symbol: "INFY", name: "Infosys", kind: "equity" }];
vi.mock("next/link", () => ({ default: (props: Record<string, unknown>) => <a {...(props as object)} /> }));
vi.mock("@/components/MarketProvider", async (original) => ({ ...(await original<object>()), useMarket: () => ({ instruments, epoch: 1 }) }));
vi.mock("@/components/DeskProvider", () => ({ useDesk: () => ({ desk: { watchlist: ["INFY"] } }) }));

let answers: Record<string, unknown> = {};
const sent: [string, unknown][] = [];
beforeEach(() => {
  sent.length = 0;
  vi.stubGlobal("fetch", async (url: string, init?: RequestInit) => {
    const path = new URL(url).pathname;
    if (init?.body) sent.push([path, JSON.parse(String(init.body))]);
    return path in answers ? new Response(JSON.stringify(answers[path])) : new Response("{}", { status: 503 });
  });
});
afterEach(() => { cleanup(); vi.unstubAllGlobals(); answers = {}; });

const mention = (id: string, title: string) => ({ id, title, url: `https://example.com/${id}`, label: "Business Standard", published_at: "2026-12-21T06:00:00Z" });
const rumour: Rumour = { id: "TCS:a", symbol: "TCS", topic: "Takeover or merger", status: "UNCONFIRMED", reports: [mention("a", "TCS in talks to buy a rival"), mention("b", "TCS nears deal")], asked: null, answer: null, started_at: "2026-12-21T06:00:00Z", changed_at: "2026-12-21T06:00:00Z" };
const soon = new Date(Date.now() + 5 * 86_400_000).toISOString().slice(0, 10);
const results: DateEvent = { symbol: "INFY", kind: "results", day: soon, title: "Results", url: "https://example.com/r.pdf", filed_at: "2026-12-21T06:00:00Z" };

test("rumours say whether the company has answered, and link to both sides", async () => {
  answers["/api/rumours"] = [rumour, { ...rumour, id: "TCS:c", status: "DENIED", answer: { ...mention("f", "TCS: Clarification on news item"), label: "NSE filing" } }];
  render(<RumoursDesk />);
  expect(await screen.findByText("Unconfirmed")).toBeTruthy();
  expect(screen.getByText("Denied")).toBeTruthy();
  expect(screen.getByRole("link", { name: /Clarification/ }).getAttribute("href")).toBe("https://example.com/f");
  expect(screen.getAllByText(/and 1 more report\b/)).toHaveLength(2);
  await userEvent.setup().click(screen.getByLabelText("Only unconfirmed ones"));
  expect(screen.queryByText("Denied")).toBeNull();
});
test("the calendar shows only what was announced, and can show the watchlist alone", async () => {
  answers["/api/calendar"] = [results, { ...results, symbol: "TCS", kind: "dividend", title: "Interim dividend, Rs 5 per share", url: null }];
  render(<CalendarDesk />);
  expect((await screen.findByRole("link", { name: "Results" })).getAttribute("href")).toBe("https://example.com/r.pdf");
  expect(screen.getByText("Interim dividend, Rs 5 per share")).toBeTruthy();
  await userEvent.setup().click(screen.getByLabelText("Only my watchlist"));
  expect(screen.queryByText("Tata Consultancy Services")).toBeNull();
  expect(screen.getByText("Infosys")).toBeTruthy();
});
test("a page without its data says so", async () => {
  render(<CalendarDesk />);
  expect(await screen.findByText("Data unavailable.")).toBeTruthy();
});
test("the brief puts the reader's shares first and marks what Gemini wrote", async () => {
  const told = (symbol: string, title: string) => ({ symbol, title, url: null, label: "Business Standard", published_at: "2026-12-22T02:00:00Z", tone: "BEARISH" as const, impact: 3, reason: "" });
  const brief: Brief = { part: "morning", day: "2026-12-22", at: "2026-12-22T03:20:00Z", since: "2026-12-21T11:00:00Z", overview: "TCS lost a client.", stories: [told("TCS", "TCS loses a client"), told("INFY", "Infosys wins an order")], more: [], rumours: [rumour], answered: [], dates: [results] };
  answers["/api/briefs"] = [brief];
  render(<BriefDesk />);
  expect(await screen.findByRole("heading", { level: 1, name: "Morning brief" })).toBeTruthy();
  const own = screen.getByRole("heading", { name: "Your shares" }).closest("section")!;
  expect(within(own).getByText("Infosys wins an order")).toBeTruthy();
  expect(within(own).queryByText("TCS loses a client")).toBeNull();
  expect(screen.getByText(/Written by Gemini/)).toBeTruthy();
});
test("a question is sent once, and its answer comes with sources and what is left for today", async () => {
  answers["/api/ask"] = { text: "It won an order [1].", by: "gemini", left: 9, sources: [{ n: 1, kind: "News", text: "TCS wins an order", url: "https://example.com/a", label: "Business Standard", at: "2026-12-22T02:00:00Z" }] };
  const user = userEvent.setup();
  render(<AskBox symbol="TCS" name="Tata Consultancy Services" />);
  await user.type(screen.getByLabelText("Your question"), "What is new?");
  await user.click(screen.getByRole("button", { name: "Ask" }));
  expect(await screen.findByText("It won an order [1].")).toBeTruthy();
  expect(screen.getByRole("link", { name: "TCS wins an order" }).getAttribute("rel")).toContain("noopener");
  expect(screen.getByText(/9 questions left today/)).toBeTruthy();
  expect(screen.getByText(/Not investment advice/)).toBeTruthy();
  expect(sent).toEqual([["/api/ask", { symbol: "TCS", question: "What is new?" }]]);
  await act(async () => {});
});
