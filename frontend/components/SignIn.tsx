"use client";

import Link from "next/link";
import { type FormEvent, useEffect, useState } from "react";
import type { Me } from "@/lib/people";
import { apiUrl, sendJson } from "./MarketProvider";

type Step = "in" | "up" | "forgot" | "reset";
const FIELD = "control mt-1 block w-full !cursor-text !bg-raised !text-ink";
const TITLES: Record<Step, string> = { in: "Sign in", up: "Make an account", forgot: "Forgot your password?", reset: "Choose a new password" };
const BUTTONS: Record<Step, string> = { in: "Sign in", up: "Make account", forgot: "Send me a code", reset: "Save and sign in" };

export function SignIn({ me }: { me: Me }) {
  const [step, setStep] = useState<Step>(me.first ? "up" : "in");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [code, setCode] = useState("");
  const [problem, setProblem] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  // The installer on a server shows a link with this code. Behind the # it is never sent along with the page's address.
  const [ownerCode, setOwnerCode] = useState("");
  useEffect(() => { setOwnerCode(new URLSearchParams(location.hash.slice(1)).get("owner") ?? ""); }, []);
  useEffect(() => { if (new URLSearchParams(location.search).get("sign-in") === "failed") setProblem("Google sign-in did not work, or this account may not be used here."); }, []);
  const go = (next: Step) => { setStep(next); setProblem(null); setPassword(""); setCode(""); };

  async function send(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    const [path, body] = { in: ["sign-in", { email, password }], up: ["sign-up", { email, password, ...(me.ready ? {} : { owner_code: ownerCode }) }], forgot: ["forgot", { email }], reset: ["reset", { email, code, password }] }[step] as [string, object];
    const answer = await sendJson("POST", `/api/auth/${path}`, body);
    setBusy(false);
    if (!answer.ok) setProblem(answer.problem);
    else if (step === "forgot") go("reset");
    else location.replace(location.pathname);
  }

  if (!me.ready && !ownerCode) return <p>This site is not ready yet. Its owner has to make the first account.</p>;
  const fresh = step === "up" || step === "reset";
  const typed = step !== "up" || me.first || me.mail; // a typed address counts only where a code can be sent to it
  return (
    <div>
      <h2 className="text-2xl font-semibold">{TITLES[step]}</h2>
      {me.first && step === "up" && <p className="mt-1.5 text-soft">The first account owns this site.</p>}
      {step === "forgot" && <p className="mt-1.5 text-soft">A code goes to your Telegram if it is connected{me.mail ? ", and to your email" : ". This site cannot send email, so without Telegram, ask its owner"}.</p>}
      {step === "reset" && <p className="mt-1.5 text-soft">If {email} has an account, a code is on its way. It works for 15 minutes.</p>}
      {me.google && (step === "in" || step === "up") && <WithGoogle />}
      {me.google && typed && (step === "in" || step === "up") && <p className="mt-4 text-sm text-soft">{step === "in" ? "Or with your password:" : "Or with an email address. We send a code to it:"}</p>}
      {!typed && <p className="mt-4 text-soft">{me.google ? "Google confirms that the address is yours, so you need no new password." : "This site cannot check email addresses yet, so it takes no new accounts."}</p>}
      {typed && <form onSubmit={send} className="mt-4 space-y-4">
        {step !== "reset" && <label className="block text-sm text-soft">Email<input type="email" required maxLength={200} autoComplete="email" value={email} onChange={(e) => setEmail(e.target.value)} className={FIELD} /></label>}
        {step === "reset" && <label className="block text-sm text-soft">Code<input required inputMode="numeric" autoComplete="one-time-code" pattern="\s*\d{8}\s*" title="8 digits" value={code} onChange={(e) => setCode(e.target.value)} className={FIELD} /></label>}
        {step !== "forgot" && <label className="block text-sm text-soft">{fresh ? "Password, at least 10 characters" : "Password"}<input type="password" required minLength={fresh ? 10 : undefined} maxLength={200} autoComplete={fresh ? "new-password" : "current-password"} value={password} onChange={(e) => setPassword(e.target.value)} className={FIELD} /></label>}
        {problem && <p role="alert" className="text-down-text">{problem}</p>}
        <button type="submit" disabled={busy} className={`control w-full font-semibold ${me.google && (step === "in" || step === "up") ? "!bg-raised !text-ink" : "!bg-straw !text-ground"}`}>{BUTTONS[step]}</button>
      </form>}
      <div className="mt-4 flex flex-wrap gap-x-6 gap-y-1 text-soft">
        {step !== "up" && <button type="button" className="py-1 underline underline-offset-4 hover:text-ink" onClick={() => go("up")}>Make an account</button>}
        {step !== "in" && <button type="button" className="py-1 underline underline-offset-4 hover:text-ink" onClick={() => go("in")}>I have an account</button>}
        {step === "in" && <button type="button" className="py-1 underline underline-offset-4 hover:text-ink" onClick={() => go("forgot")}>Forgot password</button>}
      </div>
      {step === "up" && !me.first && (typed || me.google) && <p className="mt-4 text-sm text-soft">You must be 18 or older. Your email is used to sign you in, and for nothing else. <Link href="/privacy" className="underline underline-offset-4">What is kept</Link></p>}
    </div>
  );
}

const WithGoogle = () => <a href={`${apiUrl()}/api/auth/google`} className="control mt-5 grid place-items-center !bg-straw font-semibold !text-ground">Continue with Google</a>;

/** Shown until the reader has shown that the address is theirs. Accounts from before this check see it once. */
export function ConfirmEmail({ me }: { me: Me }) {
  const [code, setCode] = useState("");
  const [said, setSaid] = useState<string | null>(null);
  async function send(event: FormEvent) {
    event.preventDefault();
    const answer = await sendJson("POST", "/api/auth/confirm", { code });
    if (answer.ok) location.replace("/"); else setSaid(answer.problem);
  }
  return (
    <main className="wrap grid min-h-dvh place-items-center py-10">
      <div className="w-full max-w-sm">
        <h1 className="text-3xl font-semibold">Is this address yours?</h1>
        <p className="mt-2 text-soft [overflow-wrap:anywhere]">{me.google || me.mail ? `Please show once that ${me.email} is yours. Nobody else can then use it here.` : `This site cannot check ${me.email} yet. Its owner can turn that on.`}</p>
        {me.google && <WithGoogle />}
        {me.google && <p className="mt-3 text-sm text-soft">Choose that same address at Google. A password that was set for it here stops working, and Telegram has to be connected again.</p>}
        {me.mail && (
          <>
            <p className="mt-5 text-soft">{me.google ? "Or enter the code" : "Enter the code"} of 8 digits that we have sent there.</p>
            <form onSubmit={send} className="mt-3 space-y-4">
              <label className="block text-sm text-soft">Code<input required inputMode="numeric" autoComplete="one-time-code" value={code} onChange={(e) => setCode(e.target.value)} className={FIELD} /></label>
              {said && <p role="alert">{said}</p>}
              <button type="submit" className={`control w-full font-semibold ${me.google ? "!bg-raised !text-ink" : "!bg-straw !text-ground"}`}>Confirm</button>
            </form>
          </>
        )}
        <div className="mt-4 flex flex-wrap gap-x-6 text-soft">
          {me.mail && <button type="button" className="py-1 underline underline-offset-4 hover:text-ink" onClick={() => void sendJson("POST", "/api/auth/confirm/again").then(() => setSaid("A new code is on its way. Look in the spam folder too."))}>Send it again</button>}
          <button type="button" className="py-1 underline underline-offset-4 hover:text-ink" onClick={() => void sendJson("POST", "/api/auth/sign-out").then(() => location.replace("/"))}>Use another email</button>
        </div>
      </div>
    </main>
  );
}
