"use client";

import { type FormEvent, useState } from "react";
import { formatWhen } from "@/lib/format";
import type { Answer } from "@/lib/types";
import { sendJson } from "./MarketProvider";

const EXAMPLES = ["What is new?", "When are the next results?", "Are there any unconfirmed reports?"];

/** Answers come from the stored news alone, and each one names its sources. */
export function AskBox({ symbol, name }: { symbol: string; name: string }) {
  const [question, setQuestion] = useState("");
  const [answer, setAnswer] = useState<Answer | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function ask(words: string) {
    setQuestion(words);
    setBusy(true);
    setProblem(null);
    const got = await sendJson<Answer>("POST", "/api/ask", { symbol, question: words });
    setBusy(false);
    if (got.ok) setAnswer(got.data); else { setAnswer(null); setProblem(got.problem); }
  }
  return (
    <section aria-labelledby="ask" className="mb-10">
      <h2 id="ask" className="text-2xl font-semibold">Ask about {name}</h2>
      <form onSubmit={(e: FormEvent) => { e.preventDefault(); void ask(question); }} className="mt-3 flex flex-wrap gap-2">
        <input aria-label="Your question" required minLength={3} maxLength={300} value={question} onChange={(e) => setQuestion(e.target.value)} placeholder="Why is it in the news?" className="control min-w-0 flex-[1_1_14rem] !cursor-text !bg-raised !text-ink" />
        <button type="submit" disabled={busy} className="control !bg-straw font-semibold !text-ground">{busy ? "Looking" : "Ask"}</button>
      </form>
      {!answer && <div className="mt-2 flex flex-wrap gap-x-5 text-sm text-soft">{EXAMPLES.map((x) => <button key={x} type="button" disabled={busy} onClick={() => void ask(x)} className="py-1 underline underline-offset-4 hover:text-ink">{x}</button>)}</div>}
      <div aria-live="polite">
        {problem && <p role="alert" className="mt-3">{problem}</p>}
        {answer && (
          <div className="panel mt-4 px-5 py-4">
            <p className="whitespace-pre-line leading-relaxed [overflow-wrap:anywhere]">{answer.text}</p>
            {answer.sources.length > 0 && (
              <ol className="mt-4 space-y-1.5 border-t border-line pt-3 text-sm text-soft">
                {answer.sources.map((s) => (
                  <li key={s.n} className="flex gap-2.5">
                    <span className="shrink-0">[{s.n}]</span>
                    <span className="min-w-0 [overflow-wrap:anywhere]">{s.url ? <a href={s.url} target="_blank" rel="noopener noreferrer nofollow" className="underline underline-offset-4 hover:text-ink">{s.text}</a> : s.text}. {s.label}{s.at && `, ${formatWhen(s.at)}`}</span>
                  </li>
                ))}
              </ol>
            )}
            <p className="mt-3 text-sm text-soft">{answer.by === "gemini" ? "Written by Gemini from these sources. It can be wrong. " : ""}Not investment advice. {answer.left === 1 ? "1 question" : `${answer.left} questions`} left today.</p>
          </div>
        )}
      </div>
      <p className="mt-3 text-sm text-soft">Only the news stored here is used. Your question goes to Google’s Gemini, so write nothing private.</p>
    </section>
  );
}
