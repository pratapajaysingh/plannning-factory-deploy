import type { Point } from "./hotspots";

export type RoomId = "mailroom" | "grill" | "lobby" | "research" | "ideas" | "writing" | "client" | "dev";

export interface RoomShape {
  id: RoomId;
  name: string;
  phase: number;
  color: string;
  optional: boolean;
  polygon: [number, number][];
  center: Point;
}

const room = (
  id: RoomId,
  name: string,
  phase: number,
  color: string,
  center: [number, number],
  polygon: [number, number][],
  optional = false,
): RoomShape => ({ id, name, phase, color, optional, polygon, center: { x: center[0], y: center[1] } });

/** Outlines traced over the reference image, in its own pixels. */
// prettier-ignore
export const ROOMS: RoomShape[] = [
  room("mailroom", "Mailroom", 1, "#3F6EB5", [215, 320],
    [[51, 281], [238, 191], [390, 268], [390, 355], [208, 443], [208, 471], [51, 393]]),
  room("grill", "Grill Room", 2, "#2A9D8F", [450, 215],
    [[243, 189], [458, 72], [639, 165], [639, 211], [462, 306], [444, 298], [391, 291], [390, 268]]),
  room("lobby", "Lobby", 0, "#C9945A", [635, 380],
    [[462, 306], [639, 211], [822, 306], [860, 372], [811, 399], [811, 466], [748, 434], [640, 489], [466, 404], [432, 375]]),
  room("research", "Research Lab", 3, "#7B5EA7", [830, 200],
    [[639, 165], [821, 72], [1041, 191], [892, 267], [892, 290], [862, 292], [822, 306], [639, 211]], true),
  room("ideas", "Idea Studio", 4, "#F39C34", [1070, 330],
    [[891, 266], [1041, 191], [1229, 279], [1229, 391], [1086, 464], [1086, 445], [905, 352], [891, 358]], true),
  room("writing", "Writing Room", 5, "#6BAA4F", [430, 530],
    [[207, 443], [386, 356], [640, 489], [640, 600], [467, 691], [207, 553]]),
  room("client", "Client Lounge", 6, "#F2C230", [785, 565],
    [[640, 489], [748, 434], [933, 530], [933, 618], [812, 691], [640, 600]]),
  room("dev", "Dev Handoff Bay", 7, "#D9534F", [955, 480],
    [[811, 399], [905, 352], [1086, 445], [1086, 547], [934, 618], [933, 530], [811, 466]]),
];

export const roomById = (id: string): RoomShape => ROOMS.find((r) => r.id === id) ?? ROOMS[0]!;
export const points = (polygon: [number, number][]): string => polygon.map((p) => p.join(",")).join(" ");
