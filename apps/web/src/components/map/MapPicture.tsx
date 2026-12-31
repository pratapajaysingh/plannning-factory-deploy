"use client";

import { useQuery } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { cq, HOTSPOTS, left, REF, top } from "@/lib/hotspots";

/** The factory as a picture. The station names are drawn over the printed ones, so they stay sharp. */
export function MapPicture({ className }: { className?: string }) {
  const { data } = useQuery({ queryKey: ["agents"], queryFn: api.agents, staleTime: Infinity });
  return (
    <div className={className} style={{ containerType: "inline-size" }}>
      <div className="relative">
        {/* eslint-disable-next-line @next/next/no-img-element -- same file the map uses, already in the cache */}
        <img
          src="/planning-factory.png"
          width={REF.w}
          height={REF.h}
          alt="The planning factory: a mailroom, grill room, research lab, idea studio, writing room, client lounge and developer handoff bay."
          className="block h-auto w-full"
        />
        {data &&
          HOTSPOTS.map(({ id, plate, lines }) => (
            <span
              key={id}
              aria-hidden
              className="absolute flex items-center bg-white font-semibold whitespace-nowrap text-[#1c2730]"
              style={{
                left: left(plate.x),
                top: top(plate.y),
                minWidth: cq(plate.w),
                height: cq(plate.h + 1),
                borderRadius: cq(9),
                padding: `0 ${cq(5)} 0 ${cq(1.5)}`,
                gap: cq(3.5),
                fontSize: cq(lines ? 9.6 : 10.4),
                lineHeight: 1.08,
              }}
            >
              <span
                className="grid shrink-0 place-items-center rounded-full bg-[#23384b] text-white"
                style={{ width: cq(14), height: cq(14), fontSize: cq(8.4) }}
              >
                {id}
              </span>
              <span className={lines && "whitespace-pre-line"}>
                {lines ? lines.join("\n") : data.stations.find((s) => s.id === id)?.game_name}
              </span>
            </span>
          ))}
      </div>
    </div>
  );
}
