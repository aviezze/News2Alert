import Link from "next/link";

export function Disclaimer({ links = [] }: { links?: [string, string][] }) {
  return (
    <footer className="wrap py-6 text-sm text-soft">
      <nav aria-label="More" className="mb-3 flex flex-wrap gap-x-5 gap-y-1">
        {[...links, ["/privacy", "Privacy"] as [string, string]].map(([href, name]) => <Link key={href} href={href} className="py-1 hover:text-ink">{name}</Link>)}
      </nav>
      <p className="max-w-[72ch]">
        For educational/informational purposes only. Not investment advice. Not SEBI-registered. Markets carry
        risk; consult a SEBI-registered investment adviser.
      </p>
    </footer>
  );
}
