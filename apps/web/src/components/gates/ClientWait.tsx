"use client";

import { useQuery } from "@tanstack/react-query";
import { Copy, ExternalLink } from "lucide-react";
import { useState } from "react";
import { ClientForm } from "@/components/ClientForm";
import { Doc } from "@/components/ui/bits";
import { Button } from "@/components/ui/button";
import { api } from "@/lib/api";
import type { Project } from "@/lib/types";

/** The client packet: a private link, plus the same questions as text. */
export function ClientWait({ project }: { project: Project }) {
  const [copied, setCopied] = useState("");
  const [here, setHere] = useState(false);
  const packet = useQuery({
    queryKey: ["packet", project.id],
    queryFn: () => api.packetMarkdown(project.id),
    staleTime: 0,
  });
  const path = `/client/${project.client_token}`;
  const copy = async (what: string, text: string): Promise<void> => {
    try {
      await navigator.clipboard.writeText(text);
      setCopied(`${what} copied.`);
    } catch {
      setCopied("Your browser blocked copying. Select the text and copy it yourself.");
    }
  };
  if (here)
    return (
      <div className="space-y-4">
        <p className="bg-soft rounded-lg px-4 py-3">
          You are answering for the client. What you send here is recorded as the client&apos;s words.
        </p>
        <ClientForm token={project.client_token} embedded />
      </div>
    );
  return (
    <div className="space-y-5">
      <p>
        Nothing was sent automatically. Give the client this link. The factory continues when they send their answers.
      </p>
      <div className="flex flex-wrap gap-2">
        <a
          href={path}
          target="_blank"
          rel="noreferrer"
          className="bg-gate inline-flex min-h-11 items-center gap-2 rounded-lg px-4 font-medium text-on-gate hover:bg-gate-light"
        >
          Open the client page <ExternalLink aria-hidden className="size-4" />
        </a>
        <Button variant="outline" onClick={() => void copy("Link", window.location.origin + path)}>
          <Copy aria-hidden className="size-4" /> Copy link
        </Button>
        <Button
          variant="outline"
          disabled={!packet.data}
          onClick={() => void copy("Questions", packet.data?.markdown ?? "")}
        >
          <Copy aria-hidden className="size-4" /> Copy questions
        </Button>
      </div>
      <p role="status">{copied}</p>
      <div className="border-line flex flex-wrap items-center justify-between gap-3 border-y py-4">
        <p>Is the client next to you?</p>
        <Button size="sm" variant="outline" onClick={() => setHere(true)}>
          Answer here
        </Button>
      </div>
      {packet.data && (
        <details>
          <summary className="py-1 font-medium">See what the client gets</summary>
          <div className="mt-2">
            <Doc>{packet.data.markdown}</Doc>
          </div>
        </details>
      )}
    </div>
  );
}
