import { STATUS, type Status } from "@/lib/status";

/** One isometric crate, about 16 px wide on the reference image. */
export function Crate({ status, size = 16 }: { status: Status; size?: number }) {
  const { color } = STATUS[status];
  const w = size / 2;
  const h = size / 4;
  return (
    <g stroke="#33291a" strokeWidth={0.9} strokeLinejoin="round">
      <path d={`M0 ${-h * 2} L${w} ${-h} L0 0 L${-w} ${-h} Z`} fill={color} />
      <path d={`M0 ${-h * 2} L${w} ${-h} L0 0 L${-w} ${-h} Z`} fill="#fff" fillOpacity={0.35} />
      <path d={`M${-w} ${-h} L0 0 V${h * 2.2} L${-w} ${h * 1.2} Z`} fill={color} />
      <path d={`M${w} ${-h} L0 0 V${h * 2.2} L${w} ${h * 1.2} Z`} fill={color} />
      <path d={`M${w} ${-h} L0 0 V${h * 2.2} L${w} ${h * 1.2} Z`} fill="#000" fillOpacity={0.22} />
    </g>
  );
}
