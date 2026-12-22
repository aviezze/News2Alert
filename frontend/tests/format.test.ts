import { formatChange, formatPercent, formatPrice, formatTime, formatVolume } from "@/lib/format";

test("prices use Indian digit grouping", () => {
  expect(formatPrice(12345678)).toBe("1,23,45,678.00");
  expect(formatPrice(1251.3)).toBe("1,251.30");
});

test("volume is in lakh and crore", () => {
  expect(formatVolume(950)).toBe("950");
  expect(formatVolume(45_210)).toBe("45,210");
  expect(formatVolume(12_40_000)).toBe("12.4 lakh");
  expect(formatVolume(99_99_999)).toBe("1 crore");
  expect(formatVolume(3_25_00_000)).toBe("3.25 crore");
  expect(formatVolume(null)).toBe("n/a");
});

test("changes always carry a sign, and a true minus", () => {
  expect(formatPercent(1.234)).toBe("+1.23%");
  expect(formatPercent(-0.5)).toBe("\u22120.50%");
  expect(formatPercent(-0.001)).toBe("0.00%");
  expect(formatPercent(null)).toBe("n/a");
  expect(formatChange(-1250.5)).toBe("\u22121,250.50");
});

test("times are shown in India whatever the computer's zone", () => {
  expect(formatTime("2026-12-21T05:30:00Z")).toBe("11:00");
});
