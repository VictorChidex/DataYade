const dev = process.env.NODE_ENV !== "production";
const api = new URL(process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000/api/v1").origin;
const live = process.env.NEXT_PUBLIC_LIVEKIT_URL ?? "ws://localhost:7880";
const egressApi = process.env.NEXT_PUBLIC_EGRESS_API_URL ? new URL(process.env.NEXT_PUBLIC_EGRESS_API_URL).origin : "http://host.docker.internal:8000";
const liveHttp = live.replace(/^ws/, "http");

// Content-Security-Policy. Next.js hydration needs inline scripts, so script-src keeps 'unsafe-inline'
// (no nonces yet); the policy still blocks foreign scripts, framing, <base>/<form> hijacking and plugins.
const csp = [
  "default-src 'self'",
  `script-src 'self' 'unsafe-inline'${dev ? " 'unsafe-eval'" : ""}`,
  "style-src 'self' 'unsafe-inline'",
  `img-src 'self' data: blob: ${api} ${egressApi}`,
  `media-src 'self' blob: ${api} ${egressApi}`,  // clips played on the stream load from the API (egress reaches it by its Docker address)
  // ipc.localhost: the desktop app's command channel (Tauri on Windows); unused and unreachable in a browser.
  `connect-src 'self' ${api} ${egressApi} ${live} ${liveHttp} http://ipc.localhost${dev ? " ws://localhost:3000" : ""}`,
  "worker-src 'self' blob:",
  `font-src 'self' data: ${api} ${egressApi}`,  // font library previews load from the API (app/routers/fontlib.py)
  "object-src 'none'",
  "base-uri 'self'",
  "form-action 'self'",
  "frame-ancestors 'none'",
].join("; ");

/** @type {import("next").NextConfig} */
export default {
  // a second build beside the usual one (e.g. a test copy against a scratch API) without touching .next
  distDir: process.env.DY_NEXT_DIST || ".next",
  poweredByHeader: false,
  allowedDevOrigins: ["host.docker.internal"], // the Egress container opens /egress-layout through this name in dev
  async headers() {
    return [{
      source: "/:path*",
      headers: [
        { key: "Content-Security-Policy", value: csp },
        { key: "X-Content-Type-Options", value: "nosniff" },
        { key: "X-Frame-Options", value: "DENY" },
        { key: "Referrer-Policy", value: "strict-origin-when-cross-origin" },
        // camera/microphone only for our own pages (the live studio); everything else off
        { key: "Permissions-Policy", value: "camera=(self), microphone=(self), display-capture=(self), geolocation=(), payment=(), usb=()" },
      ],
    }];
  },
};
