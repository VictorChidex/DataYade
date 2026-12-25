"use client";
import { useState } from "react";
import { CHAT_EMOJI, ChatLikes } from "@/lib/webinar";

/** The emoji under a chat message: one chip per emoji used (tap to add or take off yours) and a + to pick another. */
export default function ChatReactions({ likes, onToggle, can = true, name }: { likes?: ChatLikes; onToggle: (emoji: string) => void; can?: boolean; name: string }) {
  const [pick, setPick] = useState(false);
  const counts = likes?.counts ?? {}, mine = new Set(likes?.mine ?? []);
  const used = CHAT_EMOJI.filter(e => counts[e]);
  if (!used.length && !can) return null;
  return <span className="ml-1 inline-flex flex-wrap items-center gap-1 align-middle text-xs" data-testid="chat-reactions">
    {used.map(e => <button key={e} type="button" disabled={!can} onClick={() => onToggle(e)} aria-pressed={mine.has(e)} aria-label={`${e} ${counts[e]}${mine.has(e) ? ", yours" : ""}`}
      className={`rounded-full border px-1.5 leading-5 ${mine.has(e) ? "border-accent bg-accent/15 text-ink" : "border-line text-mute"} disabled:cursor-default`}>{e} {counts[e]}</button>)}
    {can && (pick
      ? <span className="inline-flex gap-0.5 rounded-full border border-line px-1" role="group" aria-label={`React to ${name}`}>
          {CHAT_EMOJI.map(e => <button key={e} type="button" aria-label={`React ${e}`} className="px-0.5 hover:scale-125" onClick={() => { onToggle(e); setPick(false); }}>{e}</button>)}
          <button type="button" aria-label="Close reactions" className="px-0.5 text-mute" onClick={() => setPick(false)}>✕</button></span>
      : <button type="button" aria-label={`Add a reaction to ${name}`} title="React" onClick={() => setPick(true)}
          className="rounded-full px-1 leading-5 text-mute opacity-60 hover:bg-raised hover:opacity-100 group-hover:opacity-100">☺+</button>)}
  </span>;
}
