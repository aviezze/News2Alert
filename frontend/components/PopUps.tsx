"use client";

import Link from "next/link";
import { useEffect } from "react";
import { headline } from "@/lib/alerts";
import { notify } from "@/lib/notify";
import { stockPath } from "@/lib/news";
import { wants } from "@/lib/people";
import type { Note, Shock, Story } from "@/lib/types";
import { useDesk } from "./DeskProvider";
import { useMarket } from "./MarketProvider";
import { SeverityMark } from "./SeverityMark";

const STAYS = 20_000;

/** New sudden moves, wherever the reader is. Critical ones wait to be closed. */
export function PopUps() {
  const { ringing, notes, told, instruments, dismiss } = useMarket();
  const { desk } = useDesk();
  const nameOf = (symbol: string) => instruments.find((i) => i.symbol === symbol)?.name ?? symbol;
  const stories = told.filter((s) => wants(desk, s) && !ringing.some((r) => r.symbol === s.symbol)).slice(-3);
  return (
    <div role="status" className="pointer-events-none fixed inset-x-4 bottom-4 z-50 flex flex-col items-end gap-3 sm:left-auto sm:w-96">
      {notes.map((n) => <NotePopUp key={n.id} note={n} dismiss={dismiss} />)}
      {stories.map((s) => <StoryPopUp key={s.id} story={s} name={nameOf(s.symbol)} dismiss={dismiss} />)}
      {ringing.map((s) => <PopUp key={s.id} shock={s} name={nameOf(s.symbol)} dismiss={dismiss} />)}
    </div>
  );
}

/** The reader asked for this one, so it stays until closed. */
function NotePopUp({ note, dismiss }: { note: Note; dismiss: (id: string) => void }) {
  useEffect(() => { notify(note.id, "Your alert", note.text); }, [note]);
  return (
    <div className="popup pointer-events-auto w-full rounded-xl bg-raised p-4 text-ink shadow-lg shadow-ground/60">
      <p className="text-sm">Your alert</p>
      <p className="mt-1.5 text-lg font-semibold">{note.text}</p>
      <div className="mt-3 flex gap-2">
        <Link href={stockPath(note.symbol)} onClick={() => dismiss(note.id)} className="control inline-flex items-center !bg-line !text-ink">See details</Link>
        <button type="button" onClick={() => dismiss(note.id)} className="control !text-ink">Close</button>
      </div>
    </div>
  );
}

function StoryPopUp({ story, name, dismiss }: { story: Story; name: string; dismiss: (id: string) => void }) {
  const { id, severity } = story;
  useEffect(() => { notify(id, `${name} is in the news`, story.title); }, [id]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    if (severity === "CRITICAL") return;
    const timer = setTimeout(() => dismiss(id), STAYS);
    return () => clearTimeout(timer);
  }, [id, severity, dismiss]);
  return (
    <div className="popup pointer-events-auto w-full rounded-xl bg-raised p-4 text-ink shadow-lg shadow-ground/60">
      <div className="flex items-baseline justify-between gap-4 text-sm"><span>News alert</span><SeverityMark severity={severity} /></div>
      <p className="mt-1.5 text-lg font-semibold">{name}</p>
      <p className="mt-0.5 [overflow-wrap:anywhere]">{story.title}</p>
      <div className="mt-3 flex gap-2">
        <Link href={stockPath(story.symbol)} onClick={() => dismiss(id)} className="control inline-flex items-center !bg-line !text-ink">See details</Link>
        <button type="button" onClick={() => dismiss(id)} className="control !text-ink">Close</button>
      </div>
    </div>
  );
}

function PopUp({ shock, name, dismiss }: { shock: Shock; name: string; dismiss: (id: string) => void }) {
  const { id, severity } = shock;
  useEffect(() => { notify(id, headline(shock, name), shock.reasons[0] ?? ""); }, [id]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    if (severity === "CRITICAL") return;
    const timer = setTimeout(() => dismiss(id), STAYS);
    return () => clearTimeout(timer);
  }, [id, severity, dismiss]);
  return (
    <div className="popup pointer-events-auto w-full rounded-xl bg-raised p-4 text-ink shadow-lg shadow-ground/60">
      <div className="flex items-baseline justify-between gap-4 text-sm"><span>{shock.simulated ? "Demo alert" : "Sudden move"}</span><SeverityMark severity={severity} /></div>
      <p className="mt-1.5 text-lg font-semibold">{headline(shock, name)}</p>
      {shock.reasons[0] && <p className="mt-1">{shock.reasons[0]}</p>}
      <div className="mt-3 flex gap-2">
        <Link href={stockPath(shock.symbol)} onClick={() => dismiss(id)} className="control inline-flex items-center !bg-line !text-ink">See details</Link>
        <button type="button" onClick={() => dismiss(id)} className="control !text-ink">Close</button>
      </div>
    </div>
  );
}
