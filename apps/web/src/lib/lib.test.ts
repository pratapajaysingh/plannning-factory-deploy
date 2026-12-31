import { readFileSync } from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";
import { GATE_STATION, GATES, HOTSPOTS, REF } from "./hotspots";
import { ROOMS } from "./rooms";
import { STATUS, STATUS_KEYS } from "./status";
import { titleFrom } from "./title";
import { diffLines } from "./utils";

const spec = readFileSync(path.resolve(import.meta.dirname, "../../../../docs/frontend.md"), "utf8");
const anchors = [...spec.matchAll(/^\| (\d+) \| [^|]+ \| (\d+) \| (\d+) \|$/gm)].map((m) => m.slice(1).map(Number));

describe("map coordinates", () => {
  it("has all 24 stations, close to the anchors in the spec", () => {
    expect(anchors).toHaveLength(24);
    for (const [id, x, y] of anchors as [number, number, number][]) {
      const spot = HOTSPOTS.find((h) => h.id === id);
      expect(spot, `station ${id}`).toBeDefined();
      const { plate, feet } = spot!;
      const points = [{ x: plate.x + plate.w / 2, y: plate.y + plate.h / 2 }, feet];
      const near = Math.min(...points.map((p) => Math.hypot(p.x - x / 1.05, p.y - y / 1.05)));
      expect(near, `station ${id}`).toBeLessThan(60);
    }
  });

  it("keeps everything inside the picture", () => {
    for (const h of HOTSPOTS) {
      expect(h.plate.x + h.plate.w).toBeLessThanOrEqual(REF.w);
      expect(h.feet.y).toBeLessThanOrEqual(REF.h);
    }
    expect(ROOMS).toHaveLength(8);
    expect(GATES.map((g) => g.station)).toEqual(GATES.map((g) => GATE_STATION[g.id]));
  });
});

/** WCAG contrast ratio of two #rrggbb colors. */
function contrast(a: string, b: string): number {
  const light = (hex: string): number => {
    const [r, g, bl] = [1, 3, 5].map((i) => {
      const c = parseInt(hex.slice(i, i + 2), 16) / 255;
      return c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
    }) as [number, number, number];
    return 0.2126 * r + 0.7152 * g + 0.0722 * bl;
  };
  const [hi, lo] = [light(a), light(b)].sort((x, y) => y - x) as [number, number];
  return (hi + 0.05) / (lo + 0.05);
}

describe("colors", () => {
  it.each(STATUS_KEYS)("%s chip is readable", (key) => {
    expect(contrast(STATUS[key].bg, STATUS[key].fg)).toBeGreaterThanOrEqual(4.5);
  });
  it.each([
    ["ink on the page", "#eef3f7", "#0e161e"],
    ["ink on soft", "#eef3f7", "#1e2b37"],
    ["muted on a panel", "#a9b6c2", "#121c26"],
    ["muted on soft", "#a9b6c2", "#1e2b37"],
    ["muted on the suggestion", "#a9b6c2", "#2a2718"],
    ["white on navy", "#ffffff", "#2b455e"],
    ["quest text", "#d3dee7", "#2b455e"],
    ["dark on gold", "#2b1e00", "#f2b62b"],
    ["gold on the suggestion", "#f5c451", "#2a2718"],
    ["red on dark red", "#ff9d95", "#3a1c1c"],
    ["green on a panel", "#6fcf8f", "#121c26"],
    ["map label", "#1c2730", "#ffffff"],
    ["map label, waiting", "#1c2730", "#ffe9a6"],
  ])("%s is readable", (_, a, b) => {
    expect(contrast(a, b)).toBeGreaterThanOrEqual(4.5);
  });
});

describe("diffLines", () => {
  it("shows added and removed lines", () => {
    expect(diffLines("a\nb\nc", "a\nx\nc\nd").filter((l) => l.kind !== "same")).toEqual([
      { kind: "removed", text: "b" },
      { kind: "added", text: "x" },
      { kind: "added", text: "d" },
    ]);
  });
});

describe("titleFrom", () => {
  it.each([
    ["We need an app like Uber for dog groomers. Launch soon.", "App like Uber for dog groomers"],
    ["Hi team, we want to build a booking site for our clinic", "Booking site for our clinic"],
    ["Fix our checkout", "Fix our checkout"],
    ["", "New project"],
  ])("%s", (text, title) => {
    expect(titleFrom(text)).toBe(title);
  });
  it("cuts long sentences between words and falls back to the file name", () => {
    expect(titleFrom("word ".repeat(40)).length).toBeLessThanOrEqual(60);
    expect(titleFrom("", "Client brief.pdf")).toBe("Client brief");
  });
});
