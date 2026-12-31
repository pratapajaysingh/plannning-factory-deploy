"use client";

import { cn } from "@/lib/utils";
import { useRunStore } from "@/store/useRunStore";

function ScrollIcon() {
  return (
    <svg viewBox="0 0 36 36" aria-hidden className="size-10 shrink-0">
      <g stroke="#263746" strokeWidth={1.3} strokeLinejoin="round">
        <path d="M6 3h21c-2 1-2.4 3-2.4 5v19H9V8C9 5 8 3 6 3Z" fill="#F4F6F6" />
        <path d="M6 3c-3 0-4 2-4 3.500S3 9 5 9h4V8C9 5 8 3 6 3Z" fill="#D5DCE0" />
        <path d="M12 27h20c0 4-2 6-5 6H11c-3 0-5-2-5-4 0-1 .500-2 1-2h2c0 3 3 3 3 0Z" fill="#E4E9EB" />
      </g>
      <path d="M12 9h9M12 13h8M12 17h6M12 21h4" stroke="#8b98a1" strokeWidth={1.4} />
      <g stroke="#4a3413" strokeWidth={1.2} strokeLinejoin="round">
        <path d="m18.500 24 1.600-5L31 6.500l3.500 3L23.500 22Z" fill="#E0A63F" />
        <path d="m18.500 24 1.600-5 3.400 3Z" fill="#F3DDB4" />
      </g>
    </svg>
  );
}

/** Bottom-left quest card, in the corner where the reference image has it. */
export function QuestCard({ onClick, onMap = true }: { onClick?: () => void; onMap?: boolean }) {
  const quest = useRunStore((s) => s.view.quest);
  const Tag = onClick ? "button" : "div";
  return (
    <Tag
      {...(onClick && { type: "button", onClick, title: "Zoom to the active room" })}
      className={cn(
        "bg-hud flex items-center gap-3.5 text-left leading-tight text-white",
        onMap ? "absolute bottom-0 left-0 z-10 rounded-tr-2xl py-3.5 pr-7 pl-5" : "w-full py-1",
      )}
    >
      <ScrollIcon />
      <span className="block">
        <span className="block text-sm text-[#d3dee7]">Current Quest:</span>
        <span className="mt-0.5 block text-lg leading-tight font-semibold">{quest.title}</span>
        {quest.next && <span className="mt-1 block text-sm text-[#d3dee7]">{quest.next}</span>}
      </span>
    </Tag>
  );
}
