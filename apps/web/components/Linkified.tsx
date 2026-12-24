// A chat message with its web addresses shown as links (opened in a new tab, without telling the site where it came from).
import { linkParts, shortLink } from "@/lib/linkify";

export default function Linkified({ text }: { text: string }) {
  return <>{linkParts(text).map((p, i) => p.href
    ? <a key={i} href={p.href} target="_blank" rel="noopener noreferrer nofollow ugc" className="break-all text-accent underline" title={p.href}>{shortLink(p.text)}</a>
    : <span key={i}>{p.text}</span>)}</>;
}
