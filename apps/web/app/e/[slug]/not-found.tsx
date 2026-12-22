export default function EventNotFound() {
  return <main className="mx-auto max-w-xl space-y-2 p-8 text-sm" data-testid="event-missing">
    <h1 className="text-lg font-semibold">Event not found</h1>
    <p className="text-mute">The link may be mistyped, or the host has deleted this event.</p>
  </main>;
}
