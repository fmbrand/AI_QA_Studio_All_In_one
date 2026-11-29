import type { EvidenceRef } from "@/lib/types";
import { evidenceLabel } from "@/lib/utils";

/** The sources an AI result cites, each with the exact quote that was verified against it. */
export function EvidenceList({ refs, empty = "No sources cited." }: { refs: EvidenceRef[]; empty?: string }) {
  if (refs.length === 0) return <p className="text-sm text-muted-foreground">{empty}</p>;
  return (
    <ul className="grid gap-2">
      {refs.map((r, i) => (
        <li key={i} className="rounded-md border bg-muted/30 px-3 py-2 text-sm">
          <p className="text-xs font-medium text-muted-foreground">
            {r.type[0].toUpperCase() + r.type.slice(1)} · {evidenceLabel(r)}
          </p>
          <blockquote className="mt-1 border-l-2 pl-2 italic">“{r.quote}”</blockquote>
        </li>
      ))}
    </ul>
  );
}
