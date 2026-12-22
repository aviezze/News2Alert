"use client";

import { Board } from "@/components/Board";
import { useMe } from "@/components/Gate";
import { IndexRow } from "@/components/IndexRow";
import { Overview } from "@/components/Overview";
import { OutsideMarket } from "@/components/OutsideMarket";
import { TodaysMoves } from "@/components/TodaysMoves";

export default function HomePage() {
  const { owner } = useMe();
  if (!owner) return <OutsideMarket />;
  return (
    <>
      <h1 className="sr-only">Market overview</h1>
      <div className="wrap">
        <IndexRow />
        <TodaysMoves />
        <Overview />
        <Board />
      </div>
    </>
  );
}
