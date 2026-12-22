// Server wrapper: titles and link previews (Open Graph / Twitter) for shared event links. The page itself runs in the browser.
import type { Metadata } from "next";
import EventClient from "./EventClient";
import { fetchEvent } from "@/lib/eventServer";
import { eventMeta } from "@/lib/webinar";

export async function generateMetadata({ params }: { params: Promise<{ slug: string }> }): Promise<Metadata> {
  const ev = await fetchEvent((await params).slug);
  return ev ? eventMeta(ev) : { title: "Event · DataYade", robots: { index: false, follow: false } };
}

export default function Page() {
  return <EventClient />;
}
