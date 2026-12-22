import { afterEach, beforeEach, vi } from "vitest";
import { openFeed } from "@/lib/socket";

class FakeSocket {
  static all: FakeSocket[] = [];
  onopen?: () => void;
  onmessage?: (e: { data: string }) => void;
  onclose?: () => void;
  closed = false;
  sent: string[] = [];
  readyState = 1;
  send(text: string) { this.sent.push(text); }
  constructor(public url: string) { FakeSocket.all.push(this); }
  close() { this.closed = true; }
  open() { this.onopen?.(); }
  say(message: object) { this.onmessage?.({ data: JSON.stringify(message) }); }
}
const last = () => FakeSocket.all.at(-1)!;

beforeEach(() => { vi.useFakeTimers(); FakeSocket.all = []; vi.stubGlobal("WebSocket", FakeSocket); });
afterEach(() => { vi.useRealTimers(); vi.unstubAllGlobals(); });

function feed() {
  const messages: object[] = [], links: boolean[] = [];
  const close = openFeed("ws://x/ws", { onMessage: (m) => messages.push(m), onLink: (up) => links.push(up) });
  return { messages, links, close };
}

test("reconnects with growing waits, and quickly again after a success", () => {
  const f = feed();
  for (const wait of [1000, 2000, 4000]) {
    last().onclose?.();
    const count = FakeSocket.all.length;
    vi.advanceTimersByTime(wait - 1);
    expect(FakeSocket.all.length).toBe(count);
    vi.advanceTimersByTime(1);
    expect(FakeSocket.all.length).toBe(count + 1);
  }
  last().open(); last().say({ type: "snapshot" });
  last().onclose?.();
  vi.advanceTimersByTime(1000);
  expect(FakeSocket.all.length).toBe(5);
  f.close();
});

test("says the link is up only after data arrives, and down when it is lost", () => {
  const f = feed();
  last().open();
  expect(f.links).toEqual([]);
  last().say({ type: "snapshot" });
  last().onclose?.();
  expect(f.links).toEqual([true, false]);
  f.close();
});

test("a silent connection is treated as lost, as after a laptop sleeps", () => {
  const f = feed();
  last().open(); last().say({ type: "snapshot" });
  vi.advanceTimersByTime(20_000);
  expect(FakeSocket.all[0]!.closed).toBe(false); // a slow server is not a lost one
  vi.advanceTimersByTime(11_000);
  expect(FakeSocket.all[0]!.closed).toBe(true);
  expect(f.links).toEqual([true, false]);
  vi.advanceTimersByTime(1000);
  expect(FakeSocket.all.length).toBe(2);
  f.close();
});

test("an open page says every few minutes that it is still there, so that a free host does not stop the site", () => {
  const f = feed();
  last().open(); last().say({ type: "snapshot" });
  for (let minute = 0; minute < 11; minute++) for (let n = 0; n < 12; n++) { vi.advanceTimersByTime(5_000); last().say({ type: "status" }); }
  expect(FakeSocket.all.length).toBe(1);
  expect(last().sent.length).toBe(2);
  f.close();
  vi.advanceTimersByTime(20 * 60_000);
  expect(last().sent.length).toBe(2);
});

test("reconnects at once when the network returns", () => {
  const f = feed();
  last().onclose?.(); vi.advanceTimersByTime(1000); last().onclose?.();
  window.dispatchEvent(new Event("online"));
  expect(FakeSocket.all.length).toBe(3);
  f.close();
});

test("messages from a replaced connection are ignored, and closing is final", () => {
  const f = feed();
  const old = last();
  old.onclose?.(); vi.advanceTimersByTime(1000);
  old.say({ type: "quotes" });
  expect(f.messages).toEqual([]);
  f.close();
  vi.advanceTimersByTime(60_000);
  expect(FakeSocket.all.length).toBe(2);
});

test("where live connections are blocked, the page asks every half minute, and stops when one opens", async () => {
  let answer: object | null = { type: "snapshot", n: 1 };
  let asked = 0;
  const messages: object[] = [], links: boolean[] = [];
  const close = openFeed("ws://x/ws", { onMessage: (m) => messages.push(m), onLink: (up) => links.push(up), ask: async () => { asked += 1; return answer as never; } });
  for (let n = 0; n < 7; n++) { last().onclose?.(); await vi.advanceTimersByTimeAsync(10_000); }
  expect(asked).toBe(3);
  expect(messages.length).toBe(3);
  expect(links).toEqual([true]); // failing to open one does not count as losing the link
  answer = null; // now the site is really gone
  last().onclose?.(); await vi.advanceTimersByTimeAsync(31_000);
  expect(links).toEqual([true, false]);
  last().say({ type: "snapshot" });
  expect(links).toEqual([true, false, true]);
  const before = asked;
  for (let n = 0; n < 12; n++) { last().say({ type: "status" }); await vi.advanceTimersByTimeAsync(5_000); }
  expect(asked).toBe(before);
  close();
});

test("a page with a live connection never asks", async () => {
  let asked = 0;
  const close = openFeed("ws://x/ws", { onMessage: () => {}, onLink: () => {}, ask: async () => { asked += 1; return null; } });
  for (let n = 0; n < 20; n++) { last().say({ type: "status" }); await vi.advanceTimersByTimeAsync(5_000); }
  expect(asked).toBe(0);
  close();
});
