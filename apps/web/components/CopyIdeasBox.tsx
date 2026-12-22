"use client";
// Title, description and hashtag ideas with copy buttons. Drafts written by rules from the transcript: edit before posting.
import { useState } from "react";
import { CopyIdeas, postText, tagsFor } from "@/lib/copyideas";
import { copyText } from "@/lib/copyText";

export default function CopyIdeasBox({ ideas, vertical = false }: { ideas: CopyIdeas; vertical?: boolean }) {
  const [title, setTitle] = useState(ideas.titles[0] ?? "");
  const [done, setDone] = useState("");
  const copy = async (text: string, what: string) => {
    setDone(await copyText(text) ? `${what} copied` : "Couldn't copy: select the text and copy it yourself");
  };
  if (!ideas.titles.length && !ideas.description) return <p className="text-mute">Not enough speech to suggest a title.</p>;
  const tags = tagsFor(ideas, vertical);
  return (
    <div className="space-y-1.5 rounded border border-line bg-raised/40 p-2" data-testid="copy-ideas">
      <div className="text-[11px] text-mute">Title ideas (pick one, then edit it)</div>
      {ideas.titles.map(t => <label key={t} className="flex items-start gap-1.5">
        <input type="radio" name={`title-${ideas.titles[0]}`} checked={title === t} onChange={() => setTitle(t)} className="mt-0.5" />
        <span className="flex-1">{t}</span>
        <button type="button" className="text-mute underline" onClick={() => copy(t, "Title")}>Copy</button></label>)}
      {ideas.description && <><div className="text-[11px] text-mute">Description</div>
        <p className="whitespace-pre-wrap" data-testid="copy-description">{ideas.description}</p></>}
      {!!tags.length && <p className="text-accent" data-testid="copy-hashtags">{tags.join(" ")}</p>}
      <div className="flex items-center gap-2">
        <button type="button" className="rounded border border-line px-2 py-0.5 hover:bg-raised" onClick={() => copy(postText(ideas, title, vertical), "Title, description and hashtags")}>Copy all</button>
        <span className="text-[11px] text-mute" aria-live="polite">{done}</span></div>
    </div>
  );
}
