import { Howl } from "howler";

/** Short tones made in code, so there are no audio files to load. Sound is off by default. */
function tone(notes: number[], seconds: number): string {
  const rate = 22050;
  const length = Math.floor(rate * seconds);
  const bytes = new Uint8Array(44 + length * 2);
  const view = new DataView(bytes.buffer);
  const text = (at: number, s: string): void => [...s].forEach((c, i) => view.setUint8(at + i, c.charCodeAt(0)));
  text(0, "RIFF");
  view.setUint32(4, 36 + length * 2, true);
  text(8, "WAVEfmt ");
  view.setUint32(16, 16, true);
  view.setUint16(20, 1, true);
  view.setUint16(22, 1, true);
  view.setUint32(24, rate, true);
  view.setUint32(28, rate * 2, true);
  view.setUint16(32, 2, true);
  view.setUint16(34, 16, true);
  text(36, "data");
  view.setUint32(40, length * 2, true);
  const step = length / notes.length;
  for (let i = 0; i < length; i++) {
    const t = (i % step) / rate;
    const wave = Math.sin(2 * Math.PI * notes[Math.floor(i / step)]! * t);
    view.setInt16(44 + i * 2, wave * Math.exp(-t * 14) * 9000, true);
  }
  let binary = "";
  for (const b of bytes) binary += String.fromCharCode(b);
  return `data:audio/wav;base64,${btoa(binary)}`;
}

const NOTES = {
  ding: { notes: [880], seconds: 0.25 },
  star: { notes: [659, 784, 1047], seconds: 0.5 },
  stamp: { notes: [165], seconds: 0.18 },
} as const;

const cache = new Map<string, Howl>();

export function play(name: keyof typeof NOTES): void {
  let sound = cache.get(name);
  if (!sound) {
    sound = new Howl({ src: [tone([...NOTES[name].notes], NOTES[name].seconds)], format: ["wav"], volume: 0.5 });
    cache.set(name, sound);
  }
  sound.play();
}
