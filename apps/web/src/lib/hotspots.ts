/**
 * Every map coordinate lives here, in pixels of the reference image (1280 x 720).
 * docs/frontend.md lists the same anchors for a 1344 x 756 canvas; divide those by 1.05.
 * Tune them with ?debug=hotspots.
 */
export const REF = { w: 1280, h: 720 } as const;

export interface Point {
  x: number;
  y: number;
}

export interface Hotspot {
  id: number;
  /** The name plate. It covers the printed one exactly. */
  plate: { x: number; y: number; w: number; h: number };
  /** Where the glowing floor ring sits. */
  feet: Point & { r: number };
  /** Free floor next to the station, for its crates. */
  crates: Point;
  /** Label lines, when the name needs two. */
  lines?: [string, string];
}

const spot = (
  id: number,
  [x, y, w, h]: [number, number, number, number],
  [fx, fy, r]: [number, number, number],
  [cx, cy]: [number, number],
  lines?: [string, string],
): Hotspot => ({ id, plate: { x, y, w, h }, feet: { x: fx, y: fy, r }, crates: { x: cx, y: cy }, lines });

export const HOTSPOTS: Hotspot[] = [
  spot(1, [172, 317, 54, 17], [196, 372, 24], [130, 412]),
  spot(2, [250, 256, 70, 17], [279, 337, 20], [292, 350]),
  spot(3, [363, 153, 78, 17], [399, 238, 20], [352, 232]),
  spot(4, [416, 207, 56, 17], [445, 278, 23], [398, 282]),
  spot(5, [540, 146, 73, 17], [556, 249, 20], [505, 283]),
  spot(6, [561, 344, 56, 17], [594, 390, 24], [640, 452]),
  spot(7, [704, 186, 72, 17], [743, 252, 22], [706, 288]),
  spot(8, [800, 135, 51, 17], [819, 217, 20], [782, 222]),
  spot(9, [790, 223, 64, 17], [823, 280, 30], [776, 296]),
  spot(10, [895, 144, 78, 17], [899, 251, 20], [864, 272]),
  spot(11, [1002, 242, 77, 17], [1042, 316, 20], [1060, 330]),
  spot(12, [994, 315, 57, 17], [1022, 398, 25], [960, 372]),
  spot(13, [1071, 347, 49, 17], [1100, 427, 27], [1040, 418]),
  spot(14, [1110, 310, 103, 17], [1138, 393, 20], [1160, 408]),
  spot(15, [301, 428, 58, 17], [337, 492, 30], [388, 494]),
  spot(16, [339, 506, 71, 26], [367, 590, 26], [300, 594], ["Question", "Strategist"]),
  spot(17, [412, 486, 55, 17], [440, 556, 24], [396, 556]),
  spot(18, [430, 563, 60, 17], [458, 626, 26], [402, 640]),
  spot(19, [514, 532, 35, 17], [533, 598, 24], [566, 606]),
  spot(20, [736, 508, 71, 26], [772, 582, 24], [690, 612], ["Answer", "Integrator"]),
  spot(21, [666, 509, 66, 17], [716, 592, 20], [836, 634]),
  spot(22, [831, 402, 87, 17], [873, 452, 24], [838, 470]),
  spot(23, [936, 420, 52, 17], [950, 504, 20], [906, 508]),
  spot(24, [1003, 451, 75, 17], [1031, 538, 20], [1046, 556]),
];

export const hotspot = (id: number): Hotspot => HOTSPOTS.find((h) => h.id === id) ?? HOTSPOTS[0]!;

/** Station 0 is the shelf for research and ideas that were not approved. */
export const SHELF: Point = { x: 1006, y: 640 };

export const cratesAt = (station: number): Point => (station === 0 ? SHELF : hotspot(station).crates);

export type GateId = "grill" | "gate1" | "originality" | "gate2" | "client" | "gate3" | "gate4";

export interface GateSpot extends Point {
  id: GateId;
  station: number;
  label: string;
  /** Gates that share a seal with another gate are only shown while open. */
  size: number;
}

export const GATES: GateSpot[] = [
  { id: "grill", station: 4, label: "PM grill", x: 493, y: 168.4, size: 36 },
  { id: "gate1", station: 8, label: "Gate 1: approve competitors", x: 872, y: 120, size: 26 },
  { id: "gate2", station: 19, label: "Gate 2: review the brief", x: 497, y: 464, size: 26 },
  { id: "gate3", station: 21, label: "Gate 3: approve the baseline", x: 869, y: 506.4, size: 36 },
  { id: "gate4", station: 24, label: "Gate 4: approve the backlog", x: 1050, y: 514, size: 26 },
];

export const GATE_STATION: Record<GateId, number> = {
  grill: 4,
  gate1: 8,
  originality: 14,
  gate2: 19,
  client: 20,
  gate3: 21,
  gate4: 24,
};

/** Converts reference pixels to a CSS length that scales with the stage. */
export const cq = (px: number): string => `${((px / REF.w) * 100).toFixed(4)}cqw`;
export const left = (x: number): string => `${((x / REF.w) * 100).toFixed(4)}%`;
export const top = (y: number): string => `${((y / REF.h) * 100).toFixed(4)}%`;
