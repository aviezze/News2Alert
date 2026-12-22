import { notice } from "@/lib/notice";
import type { Provider, Status } from "@/lib/types";

const provider = (p: Partial<Provider>): Provider =>
  ({ name: "yfinance", quality: "DELAYED", state: "up", detail: "", last_update: null, retry_at: null, ...p });
const status = (p: Partial<Status>): Status => ({ worker_alive: true, data_mode: "real", providers: [provider({})], ...p }) as Status;

test("nothing to say when all is well", () => {
  expect(notice({ linked: true, status: status({}), hasPrices: true })).toBeNull();
});
test("never connected", () => {
  expect(notice({ linked: false, status: null, hasPrices: false })).toMatch(/not answering yet/);
});
test("connection lost", () => {
  expect(notice({ linked: false, status: status({}), hasPrices: true })).toMatch(/reconnecting/i);
});
test("worker stopped", () => {
  expect(notice({ linked: true, status: status({ worker_alive: false }), hasPrices: false })).toMatch(/price service has stopped/i);
});
test("Yahoo not answering says when it tries again", () => {
  const down = provider({ state: "down", retry_at: "2026-12-21T11:22:00Z" });
  expect(notice({ linked: true, status: status({ providers: [down] }), hasPrices: false })).toMatch(/not answering.*16:52/i);
});
test("rate limited is named", () => {
  const limited = provider({ state: "rate_limited", retry_at: "2026-12-21T11:22:00Z" });
  expect(notice({ linked: true, status: status({ providers: [limited] }), hasPrices: true })).toMatch(/limiting requests/i);
});
test("first load", () => {
  expect(notice({ linked: true, status: status({ providers: [provider({ state: "connecting" })] }), hasPrices: false })).toMatch(/first prices/i);
});
