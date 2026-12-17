export const inputCls = "w-full rounded-md bg-raised border border-line px-3 py-2 text-sm outline-none focus:border-accent";
export default function AuthCard({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <main className="min-h-screen grid place-items-center p-6">
      <div className="w-full max-w-sm space-y-4 rounded-xl border border-line bg-panel p-8">
        <h1 className="text-xl font-semibold">{title}</h1>
        {children}
      </div>
    </main>
  );
}
