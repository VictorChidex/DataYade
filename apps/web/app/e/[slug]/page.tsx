// Server wrapper: titles and link previews (Open Graph / Twitter) for shared event links, and a real 404 for links to
// events that don't exist (or were deleted). The page itself runs in the browser.
import type { Metadata } from "next";
import { notFound } from "next/navigation";
import EventClient from "./EventClient";
import { fetchEvent, lookupEvent } from "@/lib/eventServer";
import { eventMeta } from "@/lib/webinar";

export async function generateMetadata({ params }: { params: Promise<{ slug: string }> }): Promise<Metadata> {
  const ev = await fetchEvent((await params).slug);
  return ev ? eventMeta(ev) : { title: "Event · DataYade", robots: { index: false, follow: false } };
}

export default async function Page({ params }: { params: Promise<{ slug: string }> }) {
  if ((await lookupEvent((await params).slug)) === "missing") notFound();
  return <EventClient />;
}
