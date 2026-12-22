import type { Desk, Note, Rule, RuleKind } from "./types";

export const KINDS: Record<RuleKind, { name: string; unit: string | null }> = {
  price_above: { name: "Price goes above", unit: "₹" }, price_below: { name: "Price goes below", unit: "₹" },
  news_good: { name: "News turns good", unit: null }, news_bad: { name: "News turns bad", unit: null },
  unusual: { name: "Unusual activity reaches", unit: "of 100" },
};

export function inWords(rule: Rule): string {
  const { name, unit } = KINDS[rule.kind];
  if (rule.value === null || unit === null) return name;
  return unit === "₹" ? `${name} ₹${rule.value.toLocaleString("en-IN")}` : `${name} ${rule.value} ${unit}`;
}

/** An alert that rings also counts as done on this page. */
export function withNotes(desk: Desk | null, notes: Note[]): Desk | null {
  if (!desk) return null;
  const said = new Map(notes.map((n) => [n.id, n]));
  return { ...desk, rules: desk.rules.map((r) => { const n = said.get(r.id); return n ? { ...r, fired_at: n.at, said: n.text } : r; }) };
}
