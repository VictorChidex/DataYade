import Link from "next/link";

export const metadata = { title: "Privacy notice — DataYade Studio" };

export default function Privacy() {
  return (
    <main className="prose-sm mx-auto max-w-2xl space-y-5 p-6 text-sm leading-relaxed">
      <h1 className="text-xl font-semibold">Privacy notice</h1>
      <p className="rounded border border-accent p-3 text-accent">Beta draft. This describes what the software actually does today. It has not been reviewed by a lawyer and is not a legal compliance statement; have it reviewed before opening beyond invited testers.</p>

      <h2 className="font-medium">What we store</h2>
      <ul className="list-disc space-y-1 pl-5">
        <li><b>Account:</b> email, display name, a salted password hash (we cannot read your password), email-verified date.</li>
        <li><b>Sessions:</b> a hashed refresh token plus the IP address and browser string of each sign-in, so you can see and end your sessions.</li>
        <li><b>Your content:</b> uploaded media, generated thumbnails/proxies/waveforms, projects, renders, studios, scenes and uploaded logos.</li>
        <li><b>Captions:</b> if you transcribe a file (or your workspace owner turns on auto-transcribe), the text of what was said is stored with that file and deleted with it. Speech recognition runs on this server; the audio is not sent to another company.</li>
        <li><b>Streaming:</b> destinations you add. Stream keys are encrypted at rest and only the last 4 characters are ever shown back.</li>
        <li><b>Live studio:</b> guests who join by link give a display name only. Live audio/video passes through our own server and is not recorded unless you start a recording or broadcast.</li>
        <li><b>Activity log:</b> security-relevant events (sign-in, password change, invites, going live) with your user id.</li>
      </ul>

      <h2 className="font-medium">Cookies</h2>
      <p>One cookie, <code>dy_refresh</code>: an httpOnly sign-in cookie, sent only to the sign-in endpoints. No analytics, advertising or third-party trackers are used.</p>

      <h2 className="font-medium">Who else sees it</h2>
      <p>Team members see their team&apos;s workspace according to their role. When you go live, the stream goes to the destinations you chose. In this beta all services run on infrastructure you control; if that changes, this notice will list each provider.</p>

      <h2 className="font-medium">How long we keep things</h2>
      <ul className="list-disc space-y-1 pl-5">
        <li>Your content: until you delete it or your account. A deleted project stays in the trash for 30 days so you can restore it, then is removed for good (or sooner if you choose &quot;Delete for good&quot;).</li>
        <li>Expired or used sign-in and email tokens, expired invitations: 30 days.</li>
        <li>Activity log and usage records: 365 days. Finished render job records: 90 days.</li>
        <li>These are purged automatically once a day.</li>
      </ul>

      <h2 className="font-medium">Your choices</h2>
      <ul className="list-disc space-y-1 pl-5">
        <li><b>See and fix:</b> your name can be edited on the account page. (Changing the email address is not built yet.)</li>
        <li><b>Download:</b> a full export, with or without your media files, on the account page.</li>
        <li><b>Delete:</b> deleting your account erases your sign-in, your personal workspace and any team you alone belong to, including the files on disk. In teams with other members you leave, and files you uploaded stay with the team. There is no undo and no grace period. Backups, if you make any, are not touched by this and must be handled separately.</li>
      </ul>
      <p><Link href="/account" className="underline">Go to account &amp; privacy</Link></p>
    </main>
  );
}
