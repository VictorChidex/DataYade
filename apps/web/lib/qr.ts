// QR codes: which links can have one, and the file names to download them under.
export const qrOk = (link: string) => /^https?:\/\/\S{1,292}$/i.test(link.trim());
export const qrPath = (link: string, format: "png" | "svg" = "png") => `/qr?d=${encodeURIComponent(link.trim())}&format=${format}`;
/** "qr-launch-night.png" from a title, or "qr-code.png". */
export function qrFilename(title: string, format: "png" | "svg" = "png"): string {
  const slug = title.toLowerCase().normalize("NFKD").replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "").slice(0, 40);
  return `qr-${slug || "code"}.${format}`;
}
/** The stream image path the server signed (anything else in shared room state is ignored). */
export const QR_STREAM_URL = /^\/qr\/[a-f0-9]{32}\.png\?d=[A-Za-z0-9%._~!*'()-]{1,960}$/;
