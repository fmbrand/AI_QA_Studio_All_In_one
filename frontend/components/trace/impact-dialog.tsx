"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Sparkles } from "lucide-react";
import { toast } from "sonner";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { ErrorState, LoadingRows } from "@/components/ui/states";
import { api, errorMessage } from "@/lib/api";
import { useAIStatus, useImpact } from "@/lib/queries";
import type { ImpactAnalysis, ImpactSuggestion } from "@/lib/types";

const ACTIONS: Record<ImpactSuggestion["kind"], { action: string; label: string; primary?: boolean }[]> = {
  review: [{ action: "keep", label: "Still valid", primary: true }, { action: "obsolete", label: "Obsolete" }, { action: "dismiss", label: "Later" }],
  update: [{ action: "apply", label: "Apply as new version", primary: true }, { action: "dismiss", label: "Dismiss" }],
  new: [{ action: "create", label: "Create draft test case", primary: true }, { action: "dismiss", label: "Dismiss" }],
};
const KIND_LABEL = { review: "Review", update: "Suggested update", new: "Regression scenario" };
const show = (v: unknown) => (Array.isArray(v) ? v.join("; ") : v == null || v === "" ? "—" : String(v));

function List({ title, items }: { title: string; items: string[] }) {
  return (
    <div>
      <p className="text-xs font-medium text-muted-foreground">{title} ({items.length})</p>
      {items.length ? <ul className="text-sm">{items.map((i) => <li key={i}>{i}</li>)}</ul> : <p className="text-sm text-muted-foreground">None</p>}
    </div>
  );
}

export function ImpactDialog({ projectId, analysisId, canEdit, onClose }: { projectId: string; analysisId: string | null; canEdit: boolean; onClose: () => void }) {
  const queryClient = useQueryClient();
  const analysis = useImpact(projectId, analysisId);
  const ai = useAIStatus();
  const url = `/projects/${projectId}/impact-analyses/${analysisId}`;
  const refresh = (a?: ImpactAnalysis) => {
    if (a) queryClient.setQueryData(["project", projectId, "impact-analysis", analysisId], a);
    queryClient.invalidateQueries({ queryKey: ["project", projectId, "traceability"] });
    queryClient.invalidateQueries({ queryKey: ["project", projectId, "test-cases"] });
    queryClient.invalidateQueries({ queryKey: ["project", projectId, "impact"] });
  };
  const suggest = useMutation({
    mutationFn: () => api.post(`${url}/suggest`),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["project", projectId, "impact-analysis", analysisId] }),
    onError: (err) => toast.error(errorMessage(err)),
  });
  const decide = useMutation({
    mutationFn: ({ id, action }: { id: string; action: string }) => api.post<ImpactAnalysis>(`${url}/suggestions/${id}`, { action }),
    onSuccess: (a) => refresh(a),
    onError: (err) => toast.error(errorMessage(err)),
  });
  const a = analysis.data;
  return (
    <Dialog open={!!analysisId} onOpenChange={(open) => !open && onClose()}>
      <DialogContent wide className="max-w-5xl">
        <DialogHeader>
          <DialogTitle>Impact of {a?.requirement_key} v{a?.from_version} → v{a?.to_version}</DialogTitle>
          <DialogDescription>
            Nothing changes until you decide: updates become new test case versions for review, new scenarios become drafts,
            and approved work is never overwritten.
          </DialogDescription>
        </DialogHeader>
        {analysis.isPending ? (
          <LoadingRows />
        ) : analysis.isError ? (
          <ErrorState error={analysis.error} onRetry={() => analysis.refetch()} />
        ) : (
          a && (
            <div className="grid gap-4 text-sm lg:grid-cols-[minmax(0,2fr)_minmax(0,3fr)]">
              <section className="grid content-start gap-3">
                <div>
                  <p className="text-xs font-medium text-muted-foreground">What changed</p>
                  <ul className="grid gap-1">
                    {a.impact.changes.map((c) => (
                      <li key={c.field}>
                        <span className="font-medium">{c.field}</span>: <span className="line-through opacity-70">{show(c.before)}</span> → {show(c.after)}
                      </li>
                    ))}
                  </ul>
                </div>
                <List title="Impacted modules" items={a.impact.modules.map((m) => `${m.name}${m.relation === "connected" ? " (connected)" : ""}`)} />
                <List title="Test cases" items={a.impact.test_cases.map((c) => `${c.key} ${c.title}${c.outdated ? " — cites v" + c.cited_version : ""}`)} />
                <List title="Automation scripts to re-check" items={a.impact.scripts.map((s) => `${s.key} ${s.name}${s.last_run ? ` (last run ${s.last_run.status})` : ""}`)} />
                <List title="Gaps" items={a.impact.gaps.map((g) => `${g.key} ${g.title}`)} />
                <List title="Bugs" items={a.impact.bugs.map((b) => `${b.key} ${b.title}`)} />
              </section>
              <section className="grid content-start gap-2">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <h3 className="font-medium">To decide ({a.suggestions.filter((s) => !s.decision).length} open)</h3>
                  {canEdit && (
                    <Button size="sm" variant="outline" disabled={!ai.data?.llm.configured || a.status === "suggesting"}
                      title={ai.data?.llm.configured ? undefined : "No language model is configured"}
                      loading={suggest.isPending || a.status === "suggesting"} onClick={() => suggest.mutate()}>
                      <Sparkles />
                      Suggest updates and regression tests
                    </Button>
                  )}
                </div>
                {a.error && <p className="text-destructive">{a.error}</p>}
                {a.impact.summary && <p className="text-muted-foreground">{a.impact.summary}</p>}
                {a.suggestions.length === 0 && <p className="text-muted-foreground">No linked test case cites an older version.</p>}
                <ul className="grid gap-2">
                  {a.suggestions.map((s) => (
                    <li key={s.id} className="rounded-md border p-3">
                      <p className="flex flex-wrap items-center gap-2">
                        <Badge variant={s.kind === "review" ? "outline" : "primary"}>{KIND_LABEL[s.kind]}</Badge>
                        {s.key && <span className="font-mono text-xs">{s.key}</span>}
                        <span className="font-medium">{s.title}</span>
                      </p>
                      {s.expected_result && <p className="mt-1">Expected: {s.expected_result}</p>}
                      <p className="mt-1 text-xs text-muted-foreground">{s.reason}</p>
                      {s.decision ? (
                        <p className="mt-2 text-xs">Decided: <span className="font-medium">{s.decision}</span>{s.created_key && ` → ${s.created_key}`}</p>
                      ) : canEdit ? (
                        <div className="mt-2 flex flex-wrap gap-2">
                          {ACTIONS[s.kind].map((x) => (
                            <Button key={x.action} size="sm" variant={x.primary ? "default" : "outline"}
                              loading={decide.isPending && decide.variables?.id === s.id && decide.variables.action === x.action}
                              onClick={() => decide.mutate({ id: s.id, action: x.action })}>
                              {x.label}
                            </Button>
                          ))}
                        </div>
                      ) : null}
                    </li>
                  ))}
                </ul>
              </section>
            </div>
          )
        )}
      </DialogContent>
    </Dialog>
  );
}
