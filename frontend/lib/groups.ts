/** The three lists that are followed for news. The site's own prices and signals cover the first one. */
export const GROUPS = { NIFTY50: "Nifty 50", NEXT50: "Nifty Next 50", MIDCAP100: "Nifty Midcap 100" } as const;
export type Group = keyof typeof GROUPS;
