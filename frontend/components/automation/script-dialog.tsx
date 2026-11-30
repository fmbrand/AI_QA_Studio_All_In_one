"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, CheckCircle2, Download, GitPullRequest, Play, Plus, Sparkles, Trash2, XCircle } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";

import { JobPanel } from "@/components/qa/job-panel";
import { RequirementStatusBadge } from "@/components/shared/badges";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input, Select, Textarea } from "@/components/ui/form";
import { ErrorState, LoadingRows } from "@/components/ui/states";
import { api, download, errorMessage } from "@/lib/api";
import { useAIStatus, useEnvironments, useGitHub, useScript } from "@/lib/queries";
import type { AutomationRun, Job, ScriptDetail, ScriptFile } from "@/lib/types";
import { cn, formatDateTime } from "@/lib/utils";
import { CommentsPanel } from "@/components/collab/comments-panel";

interface Props {
  projectId: string;
  scriptId: string | null;
  canEdit: boolean;
  onClose: () => void;
  onRunStarted: (run: AutomationRun) => void;
}

function Explanation({ script }: { script: ScriptDetail }) {
  const e = script.current.explanation;
  if (!e) return null;
  return (
    <section className="grid gap-2 rounded-md border bg-muted/30 p-3 text-sm">
      <h3 className="font-medium">What this suite does</h3>
      <p>{e.summary}</p>
      <ul className="grid gap-1">
        {e.tests.map((t) => (
          <li key={t.title}>
            <span className="font-medium">{t.title}</span>: {t.what_it_checks}
          </li>
        ))}
      </ul>
      {e.risks.length > 0 && (
        <div>
          <p className="text-xs font-medium text-muted-foreground">Risks</p>
          <ul className="list-disc pl-5">{e.risks.map((r) => <li key={r}>{r}</li>)}</ul>
        </div>
      )}
      {e.locator_improvements.length > 0 && (
        <div>
          <p className="text-xs font-medium text-muted-foreground">Locator improvements</p>
          <ul className="grid gap-1">
            {e.locator_improvements.map((l, i) => (
              <li key={i} className="font-mono text-xs">
                {l.file}: {l.current} → {l.suggested} <span className="font-sans text-muted-foreground">({l.reason})</span>
              </li>
            ))}
          </ul>
        </div>
      )}
      {e.fixture_suggestions.length > 0 && (
        <div>
          <p className="text-xs font-medium text-muted-foreground">Fixture suggestions</p>
          <ul className="list-disc pl-5">{e.fixture_suggestions.map((f) => <li key={f}>{f}</li>)}</ul>
        </div>
      )}
    </section>
  );
}

function Editor({ script, canEdit, onSave }: { script: ScriptDetail; canEdit: boolean; onSave: (files: ScriptFile[], reason: string) => Promise<void> }) {
  const [files, setFiles] = useState(script.current.files);
  const [active, setActive] = useState(0);
  const [reason, setReason] = useState("");
  const [saving, setSaving] = useState(false);
  const dirty = JSON.stringify(files) !== JSON.stringify(script.current.files);
  const violationsFor = (path: string) => script.current.violations.filter((v) => v.path === path).length;
  const f = files[active];
  return (
    <div className="grid gap-2">
      <div className="flex flex-wrap items-center gap-1" role="tablist" aria-label="Files">
        {files.map((file, i) => (
          <button key={i} role="tab" aria-selected={i === active} onClick={() => setActive(i)}
            className={cn("rounded-md border px-2 py-1 font-mono text-xs", i === active ? "border-primary bg-primary/10" : "hover:bg-accent")}>
            {file.path}
            {violationsFor(file.path) > 0 && <AlertTriangle className="ml-1 inline size-3 text-destructive" />}
          </button>
        ))}
        {canEdit && (
          <Button size="sm" variant="ghost" onClick={() => {
            setFiles([...files, { path: "pages/NewPage.ts", content: "" }]);
            setActive(files.length);
          }}>
            <Plus />
            File
          </Button>
        )}
      </div>
      {f && (
        <>
          {canEdit && (
            <div className="flex gap-2">
              <Input aria-label="File path" className="font-mono text-xs" value={f.path}
                onChange={(e) => setFiles(files.map((x, i) => (i === active ? { ...x, path: e.target.value } : x)))} />
              <Button variant="ghost" size="icon" aria-label="Remove file" disabled={files.length === 1} onClick={() => {
                setFiles(files.filter((_, i) => i !== active));
                setActive(0);
              }}>
                <Trash2 />
              </Button>
            </div>
          )}
          <Textarea aria-label={`Contents of ${f.path}`} readOnly={!canEdit} spellCheck={false} rows={18}
            className="font-mono text-xs leading-5" value={f.content}
            onChange={(e) => setFiles(files.map((x, i) => (i === active ? { ...x, content: e.target.value } : x)))} />
        </>
      )}
      {canEdit && dirty && (
        <div className="flex gap-2">
          <Input aria-label="What changed" placeholder="What changed (optional)" value={reason} onChange={(e) => setReason(e.target.value)} />
          <Button loading={saving} onClick={async () => {
            setSaving(true);
            try {
              await onSave(files, reason);
              setReason("");
            } finally {
              setSaving(false);
            }
          }}>
            Save as v{script.current_version_no + 1}
          </Button>
        </div>
      )}
    </div>
  );
}

export function ScriptDialog({ projectId, scriptId, canEdit, onClose, onRunStarted }: Props) {
  const queryClient = useQueryClient();
  const script = useScript(projectId, scriptId);
  const envs = useEnvironments(projectId);
  const ai = useAIStatus();
  const gh = useGitHub(projectId);
  const [envId, setEnvId] = useState("");
  const [explainJob, setExplainJob] = useState<string | null>(null);
  const s = script.data;
  const base = `/projects/${projectId}/automation/scripts/${scriptId}`;
  const authorized = (envs.data ?? []).filter((e) => e.authorized);
  const refresh = () => {
    queryClient.invalidateQueries({ queryKey: ["project", projectId, "scripts"] });
    queryClient.invalidateQueries({ queryKey: ["project", projectId, "script", scriptId] });
  };
  const review = useMutation({
    mutationFn: (action: "approve" | "reject") =>
      api.post(`${base}/${action}`, action === "reject" ? {} : undefined, { "If-Match": `"${s?.current_version_no}"` }),
    onSuccess: (_, action) => {
      refresh();
      toast.success(action === "approve" ? "Approved: this version can now run" : "Rejected");
    },
    onError: (err) => toast.error(errorMessage(err)),
  });
  const run = useMutation({
    mutationFn: () => api.post<AutomationRun>(`/projects/${projectId}/automation/execute`, { script_id: scriptId, environment_id: envId || authorized[0]?.id }),
    onSuccess: (r) => {
      onRunStarted(r);
      toast.success(`${r.key} started in the sandbox`);
    },
    onError: (err) => toast.error(errorMessage(err)),
  });
  const explain = useMutation({
    mutationFn: () => api.post<Job>(`${base}/explain`),
    onSuccess: (job) => setExplainJob(job.id),
    onError: (err) => toast.error(errorMessage(err)),
  });
  const pushPr = useMutation({
    mutationFn: () => api.post<{ pr_url: string; pr_number: number }>(`${base}/github`),
    onSuccess: (pr) => {
      toast.success(`Pull request #${pr.pr_number} opened`);
      window.open(pr.pr_url, "_blank", "noopener");
    },
    onError: (err) => toast.error(errorMessage(err)),
  });
  const remove = useMutation({
    mutationFn: () => api.delete(base),
    onSuccess: () => {
      refresh();
      onClose();
    },
    onError: (err) => toast.error(errorMessage(err)),
  });

  return (
    <Dialog open={!!scriptId} onOpenChange={(open) => !open && onClose()}>
      <DialogContent wide className="max-w-6xl">
        <DialogHeader>
          <DialogTitle className="flex flex-wrap items-center gap-2">
            <span className="font-mono text-sm">{s?.key}</span> {s?.name}
          </DialogTitle>
          {s && (
            <DialogDescription className="flex flex-wrap items-center gap-2">
              <RequirementStatusBadge status={s.status} />
              <span>
                v{s.current_version_no}
                {s.approved_version_no && s.approved_version_no !== s.current_version_no && ` · v${s.approved_version_no} approved and used for runs`}
              </span>
              <span>· {s.current.origin === "ai" ? "Written by AI" : s.current.origin === "manual" ? "Written by hand" : "Edited"}</span>
              {s.test_cases.map((t) => (
                <Badge key={t.id} variant="outline">{t.key}</Badge>
              ))}
            </DialogDescription>
          )}
        </DialogHeader>
        {script.isPending ? (
          <LoadingRows />
        ) : script.isError ? (
          <ErrorState error={script.error} onRetry={() => script.refetch()} />
        ) : (
          s && (
            <div className="grid gap-4 lg:grid-cols-[minmax(0,3fr)_minmax(0,2fr)]">
              <Editor key={s.current.id} script={s} canEdit={canEdit} onSave={async (files, reason) => {
                try {
                  await api.patch(base, { files, change_reason: reason || null }, s.current_version_no);
                  refresh();
                  toast.success("Saved as a new version; review it again");
                } catch (err) {
                  toast.error(errorMessage(err));
                }
              }} />
              <div className="grid content-start gap-3 text-sm">
                {canEdit && (
                  <div className="flex flex-wrap gap-2">
                    {s.status !== "approved" && (
                      <Button size="sm" disabled={s.current.violations.length > 0} title={s.current.violations.length ? "Fix the safety issues first" : undefined}
                        loading={review.isPending && review.variables === "approve"} onClick={() => review.mutate("approve")}>
                        <CheckCircle2 />
                        Approve
                      </Button>
                    )}
                    {s.status !== "rejected" && (
                      <Button size="sm" variant="outline" onClick={() => review.mutate("reject")}>
                        <XCircle />
                        Reject
                      </Button>
                    )}
                    <Button size="sm" variant="outline" disabled={!ai.data?.llm.configured} loading={explain.isPending}
                      title={ai.data?.llm.configured ? undefined : "No language model is configured"} onClick={() => explain.mutate()}>
                      <Sparkles />
                      Explain
                    </Button>
                    {s.approved_version_no && gh.data?.connected && (
                      <Button size="sm" variant="outline" loading={pushPr.isPending} title={`Open a pull request on ${gh.data.repository}`}
                        onClick={() => pushPr.mutate()}>
                        <GitPullRequest />
                        Pull request
                      </Button>
                    )}
                    <Button size="sm" variant="ghost" onClick={() => download(`${base}/download`).catch((err) => toast.error(errorMessage(err)))}>
                      <Download />
                      Zip
                    </Button>
                    <Button size="sm" variant="ghost" onClick={() => confirm(`Delete ${s.key}?`) && remove.mutate()}>
                      <Trash2 />
                      Delete
                    </Button>
                  </div>
                )}
                {canEdit && s.approved_version_no && (
                  <div className="grid gap-2 rounded-md border p-3">
                    <p className="font-medium">Run v{s.approved_version_no} in the sandbox</p>
                    {!ai.data?.sandbox.configured ? (
                      <p className="text-muted-foreground">Execution is off: the server has no sandbox (SANDBOX_ENGINE).</p>
                    ) : authorized.length === 0 ? (
                      <p className="text-muted-foreground">No authorized environment. A project admin must authorize one.</p>
                    ) : (
                      <div className="flex gap-2">
                        <Select aria-label="Environment" value={envId || authorized[0].id} onChange={(e) => setEnvId(e.target.value)}>
                          {authorized.map((e) => (
                            <option key={e.id} value={e.id}>
                              {e.name} ({e.base_url})
                            </option>
                          ))}
                        </Select>
                        <Button loading={run.isPending} onClick={() => run.mutate()}>
                          <Play />
                          Run
                        </Button>
                      </div>
                    )}
                  </div>
                )}
                {explainJob && (
                  <JobPanel projectId={projectId} jobId={explainJob} running="Explaining the suite…" refresh={["script"]}
                    done={() => "Explanation ready"} onDismiss={() => setExplainJob(null)} />
                )}
                {s.current.violations.length > 0 && (
                  <section className="rounded-md border border-destructive/50 p-3">
                    <h3 className="mb-1 flex items-center gap-1 font-medium text-destructive">
                      <AlertTriangle className="size-4" />
                      {s.current.violations.length} safety issue(s) block approval
                    </h3>
                    <ul className="grid gap-1 text-xs">
                      {s.current.violations.map((v, i) => (
                        <li key={i}>
                          <code>{v.path}{v.line ? `:${v.line}` : ""}</code> {v.message}
                        </li>
                      ))}
                    </ul>
                  </section>
                )}
                {s.uncovered.length > 0 && (
                  <p className="rounded-md border border-warning/50 bg-warning/10 px-3 py-2">
                    No test is titled with {s.uncovered.join(", ")}. Each test title should start with its TC ID.
                  </p>
                )}
                {s.tests.length > 0 && (
                  <section>
                    <h3 className="mb-1 font-medium">Tests ({s.tests.length})</h3>
                    <ul className="grid gap-1 text-xs">{s.tests.map((t) => <li key={t.file + t.title}>{t.title}</li>)}</ul>
                  </section>
                )}
                {s.current.assumptions.length > 0 && (
                  <section>
                    <h3 className="mb-1 font-medium">Assumptions to check</h3>
                    <ul className="list-disc pl-5">{s.current.assumptions.map((a) => <li key={a}>{a}</li>)}</ul>
                  </section>
                )}
                <Explanation script={s} />
                {s.versions.length > 1 && (
                  <details>
                    <summary className="cursor-pointer font-medium">History ({s.versions.length} versions)</summary>
                    <ul className="mt-2 grid gap-1 text-xs">
                      {s.versions.map((v) => (
                        <li key={v.id}>
                          v{v.version} · {v.origin} · {formatDateTime(v.created_at)}
                          {v.change_reason && ` · ${v.change_reason}`}
                          {v.violations.length > 0 && ` · ${v.violations.length} issue(s)`}
                        </li>
                      ))}
                    </ul>
                  </details>
                )}
              </div>
            </div>
          )
        )}
        {scriptId && <CommentsPanel projectId={projectId} entityType="automation_script" entityId={scriptId} canAssign={canEdit} />}
      </DialogContent>
    </Dialog>
  );
}
