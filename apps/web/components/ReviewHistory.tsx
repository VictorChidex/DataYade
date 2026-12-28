"use client";
import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { ReviewStep, stepLine } from "@/lib/review";

/** Every step of a project's approval stage, newest first (from the workspace's activity log). */
export default function ReviewHistory({ ws, project }: { ws: string; project: string }) {
  const [steps, setSteps] = useState<ReviewStep[] | null>(null);
  const [err, setErr] = useState("");
  useEffect(() => { api<{ steps: ReviewStep[] }>(`/workspaces/${ws}/projects/${project}/review-history`).then(r => setSteps(r.steps)).catch(e => setErr((e as Error).message)); }, [ws, project]);
  return <div className="px-4 pb-2 text-xs" data-testid="review-history">
    {err ? <p className="text-accent">{err}</p> : !steps ? <p className="text-mute">Loading…</p> : !steps.length ? <p className="text-mute">No review steps recorded yet.</p>
      : <ol className="space-y-0.5 border-l border-line pl-2">{steps.map((s, i) => <li key={i}>
          <span className="text-mute">{new Date(s.at).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" })} · </span>{stepLine(s)}</li>)}</ol>}
  </div>;
}
