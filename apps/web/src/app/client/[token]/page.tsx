import type { Metadata } from "next";
import { ClientForm } from "@/components/ClientForm";

export const metadata: Metadata = { title: { absolute: "Questions about your project" } };

export default async function Page({ params }: { params: Promise<{ token: string }> }) {
  const { token } = await params;
  return (
    <main className="mx-auto max-w-2xl px-5 py-10 sm:py-14">
      <ClientForm token={token} />
    </main>
  );
}
