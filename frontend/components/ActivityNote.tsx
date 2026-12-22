import type { Activity } from "@/lib/types";

const word = (score: number) => (score < 15 ? "Nothing unusual" : score < 40 ? "Slightly unusual" : score < 70 ? "Unusual" : "Very unusual");

export function ActivityNote({ activity }: { activity: Activity | null }) {
  return (
    <div>
      <p className="flex flex-wrap items-baseline justify-between gap-x-4">
        <span>Unusual activity</span>
        <strong className="font-semibold">{activity ? word(activity.score) : "Not known yet"}</strong>
      </p>
      {activity && activity.score >= 15 && (
        <>
          <p className="mt-1 text-sm text-soft">{activity.score} of 100. We cannot tell the reason from here.</p>
          <ul className="mt-1 space-y-0.5 text-sm text-soft">{activity.reasons.map((r) => <li key={r}>{r}</li>)}</ul>
        </>
      )}
    </div>
  );
}
