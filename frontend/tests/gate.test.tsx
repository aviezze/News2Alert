import { act, cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import { Gate } from "@/components/Gate";
import { NOBODY } from "@/lib/people";

afterEach(() => { cleanup(); vi.useRealTimers(); vi.unstubAllGlobals(); });

test("a site that is waking up says so, opens by itself, and later admits that something is wrong", async () => {
  vi.useFakeTimers();
  let up = false;
  vi.stubGlobal("fetch", async () => up ? new Response(JSON.stringify(NOBODY)) : new Response("", { status: 502 }));
  render(<Gate path="/" page={null}>inside</Gate>);
  await act(() => vi.advanceTimersByTimeAsync(10_000));
  expect(screen.getByText(/waking up/)).toBeTruthy();
  await act(() => vi.advanceTimersByTimeAsync(3 * 60_000));
  expect(screen.getByText(/not answering/)).toBeTruthy();
  up = true;
  await act(() => vi.advanceTimersByTimeAsync(6_000));
  expect(screen.getByText("inside")).toBeTruthy();
});
