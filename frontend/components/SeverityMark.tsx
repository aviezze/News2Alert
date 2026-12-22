import { SEVERITIES } from "@/lib/alerts";
import type { Severity } from "@/lib/types";

export function SeverityMark({ severity }: { severity: Severity }) {
  const { name, level } = SEVERITIES[severity];
  return (
    <span className="inline-flex items-center gap-2 whitespace-nowrap">
      <span className="flex gap-0.5" aria-hidden>
        {[1, 2, 3, 4].map((n) => <span key={n} className={`h-3 w-1 rounded-full ${n <= level ? "bg-straw" : "bg-line"}`} />)}
      </span>
      {name}
    </span>
  );
}
