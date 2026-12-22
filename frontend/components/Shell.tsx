"use client";

import { usePathname } from "next/navigation";
import { AsOthersBar } from "./AsOthers";
import { DeskProvider } from "./DeskProvider";
import { Disclaimer } from "./Disclaimer";
import { Gate, useMe } from "./Gate";
import { Header } from "./Header";
import { MarketProvider } from "./MarketProvider";
import { Notices } from "./Notices";
import { PopUps } from "./PopUps";
import { Welcome } from "./Welcome";

export function Shell({ children }: { children: React.ReactNode }) {
  return <Gate path={usePathname()} page={children}><MarketProvider><DeskProvider><Frame>{children}</Frame></DeskProvider></MarketProvider></Gate>;
}

function Frame({ children }: { children: React.ReactNode }) {
  const { owner, as_others } = useMe();
  return (
    <>
      <div className="flex min-h-dvh flex-col">
        {as_others && <AsOthersBar />}
        <Notices />
        <Header />
        <main className="flex-1 pb-16">{children}</main>
        <Disclaimer links={[["/about", "How it works"], ...(owner ? [["/lab", "Lag Lab"] as [string, string]] : []), ["/status", "Data sources"]]} />
      </div>
      <PopUps />
      <Welcome />
    </>
  );
}
