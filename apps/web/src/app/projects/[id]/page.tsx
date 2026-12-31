import type { Metadata } from "next";
import { Suspense } from "react";
import { ProjectScreen } from "@/components/ProjectScreen";

export const metadata: Metadata = { title: "Factory" };

export default async function Page({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return (
    <Suspense>
      <ProjectScreen key={id} projectId={id} />
    </Suspense>
  );
}
