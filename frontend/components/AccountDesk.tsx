"use client";

import { type FormEvent, useEffect, useState } from "react";
import { AsOthers } from "./AsOthers";
import { useMe } from "./Gate";
import { getJson, sendJson } from "./MarketProvider";
import { TelegramPanel } from "./TelegramPanel";

const FIELD = "control mt-1 block w-full max-w-sm !cursor-text !bg-raised !text-ink";

export function AccountDesk() {
  const me = useMe();
  return (
    <div className="wrap mt-4">
      <h1 className="text-3xl font-semibold">{me.needed ? "Account" : "Settings"}</h1>
      {me.email && (
        <p className="mt-2 flex flex-wrap items-baseline gap-x-4 text-soft">Signed in as {me.email}
          <button type="button" className="py-1 underline underline-offset-4 hover:text-ink" onClick={() => void sendJson("POST", "/api/auth/sign-out").then(() => location.replace("/"))}>Sign out</button>
        </p>
      )}
      <div className="mt-8 grid gap-x-20 gap-y-14 lg:grid-cols-2">
        <TelegramPanel />
        {me.owner && me.needed && <Sharing />}
        {me.has_password && <ChangePassword />}
        {me.needed && !me.owner && !me.as_others && <Leave hasPassword={me.has_password} />}
      </div>
    </div>
  );
}

/** For the owner: how other people get in. */
function Sharing() {
  const [site, setSite] = useState<{ address: string | null; people: number } | null>(null);
  const [copied, setCopied] = useState(false);
  useEffect(() => {
    const load = () => void getJson<{ address: string | null; people: number }>("/api/site").then(setSite);
    load();
    const timer = setInterval(load, 20_000);
    return () => clearInterval(timer);
  }, []);
  if (!site) return null;
  return (
    <section aria-labelledby="sharing">
      <h2 id="sharing" className="text-2xl font-semibold">Your site</h2>
      {site.address ? (
        <>
          <p className="mt-2 text-soft">Give this address to anyone. They make their own account.</p>
          <p className="mt-2 text-lg [overflow-wrap:anywhere]">{site.address}</p>
          <button type="button" className="control mt-3 !bg-raised !text-ink" onClick={() => void navigator.clipboard.writeText(site.address!).then(() => setCopied(true))}>{copied ? "Copied" : "Copy address"}</button>
          {site.address.endsWith(".trycloudflare.com") && <p className="mt-3 max-w-[52ch] text-sm text-soft">This address changes every time you start News2Alert, and works only while this computer is on. GO-LIVE.md in the News2Alert folder shows how to get a fixed one.</p>}
        </>
      ) : <p className="mt-2 text-soft">There is no public address right now, so only this computer can open the site.</p>}
      <p className="mt-4">{site.people === 1 ? "Only you have an account." : `${site.people.toLocaleString("en-IN")} people have an account, you included.`}</p>
      <p className="mt-2 max-w-[52ch] text-sm text-soft">Other people see news, tone, news alerts, and prices from TradingView. Live prices, signals, sudden moves and the backtest are shown to you alone.</p>
      <AsOthers />
    </section>
  );
}

function ChangePassword() {
  const [old, setOld] = useState("");
  const [fresh, setFresh] = useState("");
  const [said, setSaid] = useState<string | null>(null);
  async function send(event: FormEvent) {
    event.preventDefault();
    const answer = await sendJson("POST", "/api/auth/password", { old, new: fresh });
    setSaid(answer.ok ? "Your password is changed. Every other device is signed out." : answer.problem);
    if (answer.ok) { setOld(""); setFresh(""); }
  }
  return (
    <section aria-labelledby="password">
      <h2 id="password" className="text-2xl font-semibold">Change password</h2>
      <form onSubmit={send} className="mt-4 space-y-4">
        <label className="block text-sm text-soft">Present password<input type="password" required autoComplete="current-password" value={old} onChange={(e) => setOld(e.target.value)} className={FIELD} /></label>
        <label className="block text-sm text-soft">New password, at least 10 characters<input type="password" required minLength={10} maxLength={200} autoComplete="new-password" value={fresh} onChange={(e) => setFresh(e.target.value)} className={FIELD} /></label>
        <button type="submit" className="control !bg-raised !text-ink">Change password</button>
        {said && <p role="status">{said}</p>}
      </form>
    </section>
  );
}

function Leave({ hasPassword }: { hasPassword: boolean }) {
  const [password, setPassword] = useState("");
  const [problem, setProblem] = useState<string | null>(null);
  async function send(event: FormEvent) {
    event.preventDefault();
    const answer = await sendJson("POST", "/api/auth/delete", { password });
    if (answer.ok) location.replace("/"); else setProblem(answer.problem);
  }
  return (
    <details>
      <summary className="cursor-pointer py-1 text-soft hover:text-ink">Delete my account</summary>
      <form onSubmit={send} className="mt-3 space-y-4">
        <p className="max-w-[52ch]">This removes your email, watchlist, alerts and Telegram connection at once. It cannot be undone.</p>
        {hasPassword && <label className="block text-sm text-soft">Your password<input type="password" required autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} className={FIELD} /></label>}
        <button type="submit" className="control !bg-raised !text-down-text">Delete my account</button>
        {problem && <p role="alert" className="text-down-text">{problem}</p>}
      </form>
    </details>
  );
}
