// Title, description and hashtag ideas (GET .../transcript/copy, and each highlight's `copy`): what goes on the clipboard.
export type CopyIdeas = { titles: string[]; description: string; hashtags: string[] };

/** Hashtags for a post: the suggested ones, plus #shorts for a vertical short, no duplicates. */
export function tagsFor(c: CopyIdeas, vertical = false): string[] {
  return [...new Set([...c.hashtags, ...(vertical ? ["#shorts"] : [])].map(t => t.toLowerCase()))];
}

/** One block to paste into an upload form: title, blank line, description, blank line, hashtags. */
export function postText(c: CopyIdeas, title = c.titles[0] ?? "", vertical = false): string {
  return [title, c.description, tagsFor(c, vertical).join(" ")].filter(Boolean).join("\n\n");
}
