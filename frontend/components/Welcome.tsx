"use client";

import { useEffect, useRef } from "react";
import { useMe } from "./Gate";

const KEY = "disclaimer-accepted";

/** Must be accepted once before the app is used. */
export function Welcome() {
  const { owner } = useMe();
  const box = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    try { if (localStorage.getItem(KEY)) return; } catch { /* ask every time */ }
    box.current?.showModal();
  }, []);
  function accept() {
    try { localStorage.setItem(KEY, new Date().toISOString()); } catch { /* ask next time */ }
    box.current?.close();
  }
  return (
    <dialog ref={box} aria-labelledby="welcome" onCancel={(e) => e.preventDefault()} className="m-auto w-[min(32rem,calc(100%-2rem))] rounded-xl bg-raised p-6 text-ink backdrop:bg-ground/85">
      <h2 id="welcome" className="text-2xl font-semibold">Before you start</h2>
      <p className="mt-3">For educational/informational purposes only. Not investment advice. Not SEBI-registered. Markets carry risk; consult a SEBI-registered investment adviser.</p>
      <p className="mt-3 text-soft">{owner ? "Prices are delayed, and in tests the signals did no better than holding the shares." : "News2Alert tells you what the news says. It does not tell you what to buy or sell."} You must be 18 or older to use it.</p>
      <button type="button" onClick={accept} className="control mt-5 !bg-line !text-ink">I understand</button>
    </dialog>
  );
}
