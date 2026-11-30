"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Bug, Download, FileImage, History, Sparkles } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";

import { JobPanel } from "@/components/qa/job-panel";
import { Badge, type BadgeProps } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { EmptyState, ErrorState, LoadingRows } from "@/components/ui/states";
import { Table, TBody, TD, TH, THead, TR } from "@/components/ui/table";
import { api, download, errorMessage } from "@/lib/api";
import { useAIStatus, useRun, useRuns } from "@/lib/queries";
import type { BugReport, FailureAnalysis, Job, RunResult, RunStatus } from "@/lib/types";
import { formatBytes, timeAgo } from "@/lib/utils";

const RUN_VARIANT: Record<RunStatus, BadgeProps["variant"]> = {
  queued: "outline",
  running: "primary",
  passed: "success",
  failed: "destructive",
  error: "warning",
  cancelled: "default",
};
const FAILED = ["failed", "timedOut", "interrupted"];
const CATEGORY: Record<FailureAnalysis["category"], string> = {
  app_defect: "Application defect",
  script_defect: "Script defect",
  locator: "Locator",
  test_data: "Test data",
  environment: "Environment",
  timing: "Timing",
  unknown: "Unknown",
};

export function RunStatusBadge({ status }: { status: RunStatus }) {
  return <Badge variant={RUN_VARIANT[status]}>{status[0].toUpperCase() + status.slice(1)}</Badge>;
}

const seconds = (ms: number | null) => (ms === null ? "—" : `${(ms / 1000).toFixed(1)} s`);

function Analysis({ a }: { a: FailureAnalysis }) {
  return (
    <div className="grid gap-2 rounded-md border bg-muted/30 p-3">
      <p className="flex flex-wrap items-center gap-2 font-medium">
        <Badge variant={a.likely_app_bug ? "destructive" : "primary"}>{CATEGORY[a.category]}</Badge>
        {a.summary}
        <span className="text-xs font-normal text-muted-foreground">{a.confidence} confidence</span>
      </p>
      <p>{a.explanation}</p>
      {a.evidence.length > 0 && (
        <ul className="grid gap-1">
          {a.evidence.map((e, i) => (
            <li key={i} className="text-xs">
              <span className="text-muted-foreground">{e.source}: </span>
              <code className="whitespace-pre-wrap">{e.quote}</code>
            </li>
          ))}
        </ul>
      )}
      {a.dropped_evidence > 0 && (
        <p className="text-xs text-muted-foreground">{a.dropped_evidence} claimed quote(s) were not found in the run output and were dropped.</p>
      )}
      <p><span className="font-medium">Suggested fix:</span> {a.suggested_fix}</p>
      {a.code_change && (
        <div className="grid gap-1 text-xs">
          <p className="font-medium">{a.code_change.file}</p>
          <pre className="overflow-x-auto rounded bg-destructive/10 p-2">{a.code_change.before}</pre>
          <pre className="overflow-x-auto rounded bg-success/10 p-2">{a.code_change.after}</pre>
        </div>
      )}
      {a.locator_suggestions.length > 0 && (
        <ul className="grid gap-1 text-xs">
          {a.locator_suggestions.map((l, i) => (
            <li key={i} className="font-mono">{l.current} → {l.suggested} <span className="font-sans text-muted-foreground">({l.reason})</span></li>
          ))}
        </ul>
      )}
    </div>
  );
}

function ResultRow({ projectId, runId, r, canEdit, aiReady }: { projectId: string; runId: string; r: RunResult; canEdit: boolean; aiReady: boolean }) {
  const queryClient = useQueryClient();
  const [job, setJob] = useState<string | null>(null);
  const base = `/projects/${projectId}/automation/results/${r.id}`;
  const failed = FAILED.includes(r.status);
  const analyze = useMutation({
    mutationFn: () => api.post<Job>(`${base}/analyze`),
    onSuccess: (j) => setJob(j.id),
    onError: (err) => toast.error(errorMessage(err)),
  });
  const bug = useMutation({
    mutationFn: () => api.post<BugReport>(`${base}/bug`),
    onSuccess: (b) => {
      queryClient.invalidateQueries({ queryKey: ["project", projectId, "run", runId] });
      queryClient.invalidateQueries({ queryKey: ["project", projectId, "bugs"] });
      toast.success(`${b.key} created as a draft in Bug reports`);
    },
    onError: (err) => toast.error(errorMessage(err)),
  });
  const open = async (artifactId: string) => {
    try {
      const { url } = await api.get<{ url: string }>(`${base}/artifacts/${artifactId}/url`);
      window.open(url, "_blank", "noopener");
    } catch (err) {
      toast.error(errorMessage(err));
    }
  };
  return (
    <li className="grid gap-2 rounded-md border p-3 text-sm">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="font-medium">{r.title}</p>
        <span className="flex items-center gap-2 text-xs text-muted-foreground">
          {seconds(r.duration_ms)}
          <Badge variant={r.status === "passed" ? "success" : failed ? "destructive" : "outline"}>{r.status}</Badge>
        </span>
      </div>
      {r.error_message && <pre className="max-h-48 overflow-auto whitespace-pre-wrap rounded bg-muted/50 p-2 text-xs">{r.error_message}</pre>}
      {r.artifacts.length > 0 && (
        <div className="flex flex-wrap gap-2">
          {r.artifacts.map((a) => (
            <Button key={a.id} size="sm" variant="outline" onClick={() => open(a.id)}>
              <FileImage />
              {a.kind} <span className="text-xs text-muted-foreground">{formatBytes(a.size_bytes)}</span>
            </Button>
          ))}
        </div>
      )}
      {failed && canEdit && (
        <div className="flex flex-wrap gap-2">
          <Button size="sm" variant="outline" disabled={!aiReady} loading={analyze.isPending} title={aiReady ? undefined : "No language model is configured"}
            onClick={() => analyze.mutate()}>
            <Sparkles />
            {r.analysis ? "Analyse again" : "Analyse failure"}
          </Button>
          {!r.bug_id && (
            <Button size="sm" variant="outline" loading={bug.isPending} onClick={() => bug.mutate()}>
              <Bug />
              Create bug report
            </Button>
          )}
          {r.bug_id && <span className="self-center text-xs text-muted-foreground">Bug report created</span>}
        </div>
      )}
      {job && (
        <JobPanel projectId={projectId} jobId={job} running="Analysing the failure…" refresh={["run"]} done={() => "Analysis ready"}
          onDismiss={() => setJob(null)} />
      )}
      {r.analysis && <Analysis a={r.analysis} />}
    </li>
  );
}

function RunDialog({ projectId, runId, canEdit, onClose }: { projectId: string; runId: string | null; canEdit: boolean; onClose: () => void }) {
  const run = useRun(projectId, runId);
  const ai = useAIStatus();
  const queryClient = useQueryClient();
  const cancel = useMutation({
    mutationFn: () => api.post(`/projects/${projectId}/automation/runs/${runId}/cancel`),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["project", projectId] }),
    onError: (err) => toast.error(errorMessage(err)),
  });
  const r = run.data;
  return (
    <Dialog open={!!runId} onOpenChange={(open) => !open && onClose()}>
      <DialogContent wide className="max-w-5xl">
        <DialogHeader>
          <DialogTitle className="flex flex-wrap items-center gap-2">
            <span className="font-mono text-sm">{r?.key}</span> {r?.script.key} {r?.script.name}
            {r && <RunStatusBadge status={r.status} />}
          </DialogTitle>
          {r && (
            <DialogDescription>
              v{r.script.version} on {r.environment.name}{r.environment.base_url && ` (${r.environment.base_url})`}
              {r.source === "ci" && " · reported by CI"}
              {r.commit_sha && ` · ${r.commit_sha.slice(0, 7)}`} · {r.totals.passed ?? 0} passed,{" "}
              {r.totals.failed ?? 0} failed, {r.totals.skipped ?? 0} skipped · {seconds(r.duration_ms)}
            </DialogDescription>
          )}
        </DialogHeader>
        {run.isPending ? (
          <LoadingRows />
        ) : run.isError ? (
          <ErrorState error={run.error} onRetry={() => run.refetch()} />
        ) : (
          r && (
            <div className="grid gap-3 text-sm">
              <div className="flex flex-wrap gap-2">
                {r.ci_url && (
                  <Button size="sm" variant="outline" asChild>
                    <a href={r.ci_url} target="_blank" rel="noopener noreferrer">Open CI run</a>
                  </Button>
                )}
                <Button size="sm" variant="outline" onClick={() => download(`/projects/${projectId}/automation/runs/${r.id}/report`).catch((err) => toast.error(errorMessage(err)))}>
                  <Download />
                  Execution report
                </Button>
                {canEdit && r.status === "queued" && (
                  <Button size="sm" variant="ghost" loading={cancel.isPending} onClick={() => cancel.mutate()}>Cancel run</Button>
                )}
              </div>
              {(r.status === "queued" || r.status === "running") && (
                <p className="text-muted-foreground">{r.status === "queued" ? "Waiting for the worker…" : "Running in the sandbox…"}</p>
              )}
              {r.error && <p className="rounded-md border border-warning/50 bg-warning/10 px-3 py-2">{r.error}</p>}
              <ul className="grid gap-2">
                {r.results.map((res) => (
                  <ResultRow key={res.id} projectId={projectId} runId={r.id} r={res} canEdit={canEdit} aiReady={ai.data?.llm.configured ?? false} />
                ))}
              </ul>
              {r.log && (
                <details>
                  <summary className="cursor-pointer font-medium">Runner log</summary>
                  <pre className="mt-2 max-h-80 overflow-auto whitespace-pre-wrap rounded bg-muted/50 p-2 text-xs">{r.log}</pre>
                </details>
              )}
            </div>
          )
        )}
      </DialogContent>
    </Dialog>
  );
}

export function RunsPanel({ projectId, canEdit, openRunId, onOpen }: { projectId: string; canEdit: boolean; openRunId: string | null; onOpen: (id: string | null) => void }) {
  const runs = useRuns(projectId);
  const rows = runs.data ?? [];
  return (
    <section className="grid gap-3">
      {runs.isPending ? (
        <LoadingRows />
      ) : runs.isError ? (
        <ErrorState error={runs.error} onRetry={() => runs.refetch()} />
      ) : rows.length === 0 ? (
        <EmptyState icon={History} title="No runs yet" description="Approve a script, then run it on an authorized environment." />
      ) : (
        <Table>
          <THead>
            <TR>
              <TH className="w-24">Run</TH>
              <TH>Script</TH>
              <TH className="hidden md:table-cell">Environment</TH>
              <TH className="hidden md:table-cell">Results</TH>
              <TH>Status</TH>
            </TR>
          </THead>
          <TBody>
            {rows.map((r) => (
              <TR key={r.id}>
                <TD className="font-mono text-xs">
                  <button className="hover:underline" onClick={() => onOpen(r.id)}>{r.key}</button>
                </TD>
                <TD>
                  <button className="text-left font-medium hover:underline" onClick={() => onOpen(r.id)}>{r.script.key} {r.script.name}</button>
                  <span className="block text-xs text-muted-foreground">
                    v{r.script.version} · {r.source === "ci" ? "CI" : "Sandbox"} · {timeAgo(r.created_at)}
                  </span>
                </TD>
                <TD className="hidden md:table-cell">{r.environment.name}</TD>
                <TD className="hidden text-xs md:table-cell">
                  {r.totals.passed ?? 0} passed · {r.totals.failed ?? 0} failed · {seconds(r.duration_ms)}
                </TD>
                <TD><RunStatusBadge status={r.status} /></TD>
              </TR>
            ))}
          </TBody>
        </Table>
      )}
      <RunDialog projectId={projectId} runId={openRunId} canEdit={canEdit} onClose={() => onOpen(null)} />
    </section>
  );
}
