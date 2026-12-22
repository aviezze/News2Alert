"use client";

import Link from "next/link";
import { createContext, useContext, useEffect, useState } from "react";
import { type Me, NOBODY } from "@/lib/people";
import { FrontPage } from "./FrontPage";
import { getJson } from "./MarketProvider";
import { ConfirmEmail } from "./SignIn";

const Context = createContext<Me>(NOBODY);
export const useMe = () => useContext(Context);
const RETRY = 5_000;
const WAKING = 24; // tries. A free host stops the site when nobody uses it, and the next visit starts it again
const OPEN_TO_ALL = ["/privacy"];

/** Shows the front page until the reader has signed in. A page open to all shows alone, without the menu and the live feed. */
export function Gate({ children, path, page }: { children: React.ReactNode; path: string; page: React.ReactNode }) {
  const [me, setMe] = useState<Me | null | undefined>(undefined); // undefined: still asking; null: no answer
  const [tries, setTries] = useState(0);
  useEffect(() => {
    let timer: ReturnType<typeof setTimeout>;
    let current = true;
    const ask = () => void getJson<Me>("/api/auth/me").then((found) => {
      if (!current) return;
      if (found) setMe(found); else { setMe(null); setTries((n) => n + 1); timer = setTimeout(ask, RETRY); }
    });
    ask();
    return () => { current = false; clearTimeout(timer); };
  }, []);
  if (OPEN_TO_ALL.includes(path) && !me?.email) return <main className="pb-16">{page}</main>;
  if (me === undefined) return <p className="wrap py-10 text-soft">Opening News2Alert</p>;
  if (me === null) return <p className="wrap py-10">{tries < WAKING ? "News2Alert is waking up. This takes up to a minute, and then the page opens by itself." : "News2Alert is not answering right now. This page keeps trying."}</p>;
  if (me.needed && !me.email) return <FrontPage me={me} />;
  if (me.needed && !me.confirmed) return <ConfirmEmail me={me} />;
  return <Context value={me}>{children}</Context>;
}

export function AccountLink() {
  const me = useMe();
  return <Link href="/account" className="hover:text-ink">{me.needed ? "Account" : "Settings"}</Link>;
}
