"use client";

import { useEffect, useState } from "react";
import { LEVELS } from "@/lib/people";
import type { PhoneAlerts } from "@/lib/types";
import { useDesk } from "./DeskProvider";
import { useMe } from "./Gate";
import { sendJson } from "./MarketProvider";

const LOOK_EVERY = 2_500;
const GIVE_UP = 15 * 60_000; // the link stops working then

export function TelegramPanel() {
  const { desk, save, refresh } = useDesk();
  const { owner } = useMe();
  const [link, setLink] = useState<string | null>(null);
  const [said, setSaid] = useState<string | null>(null);
  const chat = desk?.chat ?? null;

  useEffect(() => {
    if (!link || chat) return;
    const timer = setInterval(refresh, LOOK_EVERY);
    const stop = setTimeout(() => setLink(null), GIVE_UP);
    return () => { clearInterval(timer); clearTimeout(stop); };
  }, [link, chat, refresh]);
  if (!desk) return null;

  async function connect() {
    const tab = window.open("", "_blank"); // opened at once, because browsers block a tab that opens later
    const answer = await sendJson<{ url: string }>("POST", "/api/telegram/link");
    if (!answer.ok) { tab?.close(); setSaid(answer.problem); return; }
    setSaid(null);
    setLink(answer.data.url);
    if (tab) { tab.opener = null; tab.location.replace(answer.data.url); }
  }
  const act = async (method: string, path: string, body?: unknown, done?: string) => { const wrong = await save(method, path, body); setSaid(wrong ?? done ?? null); };
  const phone = (change: Partial<PhoneAlerts>) => void act("PUT", "phone", { ...desk.phone, ...change });

  return (
    <section aria-labelledby="telegram">
      <h2 id="telegram" className="text-2xl font-semibold">Telegram</h2>
      {owner && desk.bot_problem && <p className="panel mt-3 px-4 py-2.5">{desk.bot_problem}</p>}
      {chat ? (
        <>
          <p className="mt-2">Connected to {chat.name}{chat.paused && ", but alerts are paused"}.</p>
          <div className="mt-3 flex flex-wrap gap-2">
            <button type="button" className="control !bg-raised !text-ink" onClick={() => void act("POST", "/api/telegram/test", undefined, "A test is on its way to your phone.")}>Send a test</button>
            <button type="button" className="control !bg-raised !text-ink" onClick={() => void act("PUT", "/api/telegram/paused", { paused: !chat.paused })}>{chat.paused ? "Start alerts again" : "Pause alerts"}</button>
            <button type="button" className="control" onClick={() => { setLink(null); void act("DELETE", "/api/telegram"); }}>Disconnect</button>
          </div>
        </>
      ) : desk.bot ? (
        <>
          <p className="mt-2 text-soft">Get your alerts as messages. Telegram opens, and you press Start.</p>
          <button type="button" className="control mt-3 !bg-straw font-semibold !text-ground" onClick={() => void connect()}>Connect Telegram</button>
          {link && <p className="mt-3">Waiting for you to press Start in Telegram. If it did not open, <a href={link} target="_blank" rel="noopener noreferrer" className="underline underline-offset-4">open it here</a>.</p>}
        </>
      ) : <p className="mt-2 text-soft">{owner ? "No bot is running. In the News2Alert folder, open extras and double-click setup-telegram. For a site on a server, use put-online there." : "This site has no Telegram bot yet."}</p>}
      {said && <p role="status" className="mt-3">{said}</p>}

      <h3 className="mt-8 font-semibold">Which alerts reach you</h3>
      <p className="mt-1 text-sm text-soft">On Telegram, and as pop-ups on this site.</p>
      <div className="mt-3 flex flex-wrap items-center gap-x-6 gap-y-3">
        <select aria-label="How important" value={desk.phone.shocks_from} onChange={(e) => phone({ shocks_from: e.target.value as PhoneAlerts["shocks_from"] })} className="control">
          {LEVELS.map(([key, name]) => <option key={key} value={key}>{name}</option>)}
        </select>
        <label className="flex items-center gap-2"><input type="checkbox" checked={desk.phone.only_watchlist} onChange={(e) => phone({ only_watchlist: e.target.checked })} className="size-4 accent-straw" />Only shares on my watchlist</label>
        <label className="flex items-center gap-2"><input type="checkbox" checked={desk.phone.brief} onChange={(e) => phone({ brief: e.target.checked })} className="size-4 accent-straw" />Morning and evening brief on Telegram</label>
      </div>
    </section>
  );
}
