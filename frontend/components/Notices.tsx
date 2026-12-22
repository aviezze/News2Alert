"use client";

import { notice } from "@/lib/notice";
import { useMe } from "./Gate";
import { useMarket } from "./MarketProvider";

export function Notices() {
  const { status, linked, quotes, tried } = useMarket();
  const { owner } = useMe();
  const problem = status || tried ? notice({ linked, status, hasPrices: !owner || Object.keys(quotes).length > 0 }) : null;
  const replay = status?.data_mode === "demo" ? status.replay : null;

  return (
    <div className="space-y-px">
      {status?.data_mode === "demo" && (
        <p className="flex flex-wrap gap-x-3 wrap bg-straw py-1.5 text-ground">
          <strong className="font-semibold">DEMO</strong>
          <span>
            {replay?.label ?? "Replay"}.
            {replay?.kind === "simulated" && " Every stock starts the day at ₹1,000."}
            {replay && ` One ${replay.label.includes("hourly") ? "hour" : "minute"} of trading plays every ${+(60 / replay.speed).toFixed(1)} s.`}
          </span>
        </p>
      )}
      <div role="status">
        {problem && <p className="wrap bg-raised py-2">{problem}</p>}
      </div>
    </div>
  );
}
