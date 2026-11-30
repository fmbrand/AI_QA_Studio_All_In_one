"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, Copy, Download, Paperclip, Pencil, Trash2 } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";

import { EvidenceList } from "@/components/qa/evidence-list";
import { BugStatusBadge, NeedsConfirmation, SeverityBadge } from "@/components/shared/badges";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Field, Input, Select, Textarea } from "@/components/ui/form";
import { ErrorState, LoadingRows } from "@/components/ui/states";
import { api, download, errorMessage, fetchFile } from "@/lib/api";
import { useBug } from "@/lib/queries";
import type { BugLine, BugReport, BugStyle, Module } from "@/lib/types";
import { BUG_FIELD_LABELS, BUG_PRIORITIES, formatBytes, parseLines, SEVERITY_LABELS } from "@/lib/utils";
import { CommentsPanel } from "@/components/collab/comments-panel";

interface Props {
  projectId: string;
  bugId: string | null;
  modules: Module[];
  canEdit: boolean;
  onClose: () => void;
}

const STYLE_LABELS: Record<BugStyle, string> = { professional: "Professional QA", bug_report: "[BUG] report" };

function Lines({ lines, ordered }: { lines: BugLine[]; ordered?: boolean }) {
  const Tag = ordered ? "ol" : "ul";
  return (
    <Tag className={ordered ? "list-decimal pl-5" : "list-disc pl-5"}>
      {lines.map((l, i) => (
        <li key={i}>
          {l.text}{" "}
          {l.basis === "inferred" && (
            <Badge variant="warning" title="Not in your evidence; the AI inferred it">
              inferred
            </Badge>
          )}
        </li>
      ))}
    </Tag>
  );
}

function Editor({ bug, modules, onSave, onCancel }: {
  bug: BugReport;
  modules: Module[];
  onSave: (changes: Record<string, unknown>) => Promise<void>;
  onCancel: () => void;
}) {
  const [v, setV] = useState({
    title: bug.title,
    description: bug.description,
    environment: bug.environment,
    preconditions: bug.preconditions.map((l) => l.text).join("\n"),
    steps: bug.steps.map((l) => l.text).join("\n"),
    expected_result: bug.expected_result,
    actual_result: bug.actual_result,
    severity: bug.severity ?? "",
    priority: bug.priority ?? "",
    module_id: bug.module_id ?? "",
    suggested_root_cause: bug.suggested_root_cause ?? "",
  });
  const [unconfirmed, setUnconfirmed] = useState(new Set(bug.needs_confirmation));
  const [saving, setSaving] = useState(false);
  const set = (k: keyof typeof v) => (e: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement | HTMLSelectElement>) =>
    setV({ ...v, [k]: e.target.value });
  // Lines a reviewer keeps keep their basis; new or changed lines are the reviewer's own, so "reported".
  const toLines = (text: string, old: BugLine[]): BugLine[] =>
    parseLines(text).map((t) => ({ text: t, basis: old.find((l) => l.text === t)?.basis ?? "reported" }));

  return (
    <form
      className="grid gap-3"
      onSubmit={async (e) => {
        e.preventDefault();
        setSaving(true);
        try {
          await onSave({
            ...v,
            preconditions: toLines(v.preconditions, bug.preconditions),
            steps: toLines(v.steps, bug.steps),
            severity: v.severity || null,
            priority: v.priority || null,
            module_id: v.module_id || null,
            suggested_root_cause: v.suggested_root_cause.trim() || null,
            needs_confirmation: [...unconfirmed],
          });
        } finally {
          setSaving(false);
        }
      }}
    >
      <Field label="Title" htmlFor="bug-title" required>
        <Input id="bug-title" required maxLength={300} value={v.title} onChange={set("title")} />
      </Field>
      <Field label="Description" htmlFor="bug-desc">
        <Textarea id="bug-desc" rows={2} value={v.description} onChange={set("description")} />
      </Field>
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label="Environment" htmlFor="bug-env">
          <Input id="bug-env" value={v.environment} onChange={set("environment")} />
        </Field>
        <Field label="Module" htmlFor="bug-module">
          <Select id="bug-module" value={v.module_id} onChange={set("module_id")}>
            <option value="">No module</option>
            {modules.map((m) => (
              <option key={m.id} value={m.id}>
                {m.name}
              </option>
            ))}
          </Select>
        </Field>
        <Field label="Severity" htmlFor="bug-severity">
          <Select id="bug-severity" value={v.severity} onChange={set("severity")}>
            <option value="">Not set</option>
            {Object.entries(SEVERITY_LABELS).map(([k, l]) => (
              <option key={k} value={k}>
                {l}
              </option>
            ))}
          </Select>
        </Field>
        <Field label="Priority" htmlFor="bug-priority">
          <Select id="bug-priority" value={v.priority} onChange={set("priority")}>
            <option value="">Not set</option>
            {BUG_PRIORITIES.map((p) => (
              <option key={p} value={p}>
                {p}
              </option>
            ))}
          </Select>
        </Field>
      </div>
      <Field label="Preconditions" htmlFor="bug-pre" hint="One per line.">
        <Textarea id="bug-pre" rows={2} value={v.preconditions} onChange={set("preconditions")} />
      </Field>
      <Field label="Steps to reproduce" htmlFor="bug-steps" hint="One per line.">
        <Textarea id="bug-steps" rows={4} value={v.steps} onChange={set("steps")} />
      </Field>
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label="Expected result" htmlFor="bug-expected">
          <Textarea id="bug-expected" rows={2} value={v.expected_result} onChange={set("expected_result")} />
        </Field>
        <Field label="Actual result" htmlFor="bug-actual">
          <Textarea id="bug-actual" rows={2} value={v.actual_result} onChange={set("actual_result")} />
        </Field>
      </div>
      <Field label="Suggested root cause" htmlFor="bug-cause" hint="Leave empty unless there is evidence for it.">
        <Textarea id="bug-cause" rows={2} value={v.suggested_root_cause} onChange={set("suggested_root_cause")} />
      </Field>
      {bug.needs_confirmation.length > 0 && (
        <fieldset className="grid gap-1 rounded-md border p-3 text-sm">
          <legend className="px-1 font-medium">Still needs confirmation (untick what you have checked)</legend>
          {bug.needs_confirmation.map((f) => (
            <label key={f} className="flex items-center gap-2">
              <input
                type="checkbox"
                checked={unconfirmed.has(f)}
                onChange={(e) =>
                  setUnconfirmed((s) => {
                    const next = new Set(s);
                    if (e.target.checked) next.add(f);
                    else next.delete(f);
                    return next;
                  })
                }
              />
              {BUG_FIELD_LABELS[f] ?? f}
            </label>
          ))}
        </fieldset>
      )}
      <div className="flex justify-end gap-2">
        <Button type="button" variant="outline" onClick={onCancel}>
          Cancel
        </Button>
        <Button type="submit" loading={saving}>
          Save
        </Button>
      </div>
    </form>
  );
}

export function BugDialog({ projectId, bugId, modules, canEdit, onClose }: Props) {
  const queryClient = useQueryClient();
  const bug = useBug(projectId, bugId);
  const [editing, setEditing] = useState(false);
  const base = `/projects/${projectId}/bugs/${bugId}`;
  const refresh = () => {
    queryClient.invalidateQueries({ queryKey: ["project", projectId, "bugs"] });
    queryClient.invalidateQueries({ queryKey: ["project", projectId, "bug", bugId] });
  };
  const patch = useMutation({
    mutationFn: (changes: Record<string, unknown>) => api.patch(base, changes, bug.data?.version),
    onSuccess: refresh,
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
  const copy = async () => {
    try {
      const text = await (await fetchFile(`${base}/export`)).text();
      await navigator.clipboard.writeText(text);
      toast.success("Copied as Markdown");
    } catch (err) {
      toast.error(errorMessage(err));
    }
  };
  const openAttachment = async (id: string) => {
    try {
      const { url } = await api.get<{ url: string }>(`${base}/attachments/${id}/url`);
      window.open(url, "_blank", "noopener");
    } catch (err) {
      toast.error(errorMessage(err));
    }
  };
  const b = bug.data;
  const unsure = (field: string) => b?.needs_confirmation.includes(field) && <NeedsConfirmation />;
  const close = () => {
    setEditing(false);
    onClose();
  };

  return (
    <Dialog open={!!bugId} onOpenChange={(open) => !open && close()}>
      <DialogContent wide>
        <DialogHeader>
          <DialogTitle className="flex flex-wrap items-center gap-2">
            <span className="font-mono text-sm">{b?.key}</span> {b?.title}
          </DialogTitle>
          {b && (
            <DialogDescription className="flex flex-wrap items-center gap-2">
              <BugStatusBadge status={b.status} /> <SeverityBadge severity={b.severity} />
              {b.priority ? <Badge>{b.priority}</Badge> : unsure("priority")}
            </DialogDescription>
          )}
        </DialogHeader>
        {bug.isPending ? (
          <LoadingRows />
        ) : bug.isError ? (
          <ErrorState error={bug.error} onRetry={() => bug.refetch()} />
        ) : (
          b &&
          (b.status === "generating" ? (
            <p className="text-sm text-muted-foreground">Writing the report…</p>
          ) : editing ? (
            <Editor
              bug={b}
              modules={modules}
              onCancel={() => setEditing(false)}
              onSave={async (changes) => {
                await patch.mutateAsync(changes);
                setEditing(false);
                toast.success("Saved");
              }}
            />
          ) : (
            <div className="grid gap-4 text-sm">
              {b.error && <p className="rounded-md border border-destructive/50 px-3 py-2 text-destructive">{b.error}</p>}
              <div className="flex flex-wrap items-center gap-2">
                <Select
                  aria-label="Report style"
                  className="w-44"
                  value={b.style}
                  disabled={!canEdit}
                  onChange={(e) => patch.mutate({ style: e.target.value })}
                >
                  {Object.entries(STYLE_LABELS).map(([k, l]) => (
                    <option key={k} value={k}>
                      {l}
                    </option>
                  ))}
                </Select>
                <Button size="sm" variant="outline" onClick={copy}>
                  <Copy />
                  Copy
                </Button>
                <Button size="sm" variant="outline" onClick={() => download(`${base}/export`).catch((err) => toast.error(errorMessage(err)))}>
                  <Download />
                  Markdown
                </Button>
                {canEdit && (
                  <>
                    <Button size="sm" variant="outline" onClick={() => setEditing(true)}>
                      <Pencil />
                      Edit
                    </Button>
                    {b.status === "draft" && (
                      <Button
                        size="sm"
                        disabled={b.needs_confirmation.length > 0}
                        title={b.needs_confirmation.length ? "Confirm or fix the flagged fields first (Edit)" : undefined}
                        loading={patch.isPending && patch.variables?.status === "final"}
                        onClick={() => patch.mutate({ status: "final" })}
                      >
                        <CheckCircle2 />
                        Mark final
                      </Button>
                    )}
                    <Button size="sm" variant="ghost" loading={remove.isPending} onClick={() => confirm(`Delete ${b.key}?`) && remove.mutate()}>
                      <Trash2 />
                      Delete
                    </Button>
                  </>
                )}
              </div>
              {b.needs_confirmation.length > 0 && (
                <p className="rounded-md border border-warning/50 bg-warning/10 px-3 py-2">
                  Not backed by your evidence, please confirm:{" "}
                  {b.needs_confirmation.map((f) => BUG_FIELD_LABELS[f] ?? f).join(", ")}.
                </p>
              )}
              {b.description && <p>{b.description}</p>}
              <dl className="grid gap-3 sm:grid-cols-[10rem_1fr]">
                <dt className="text-muted-foreground">Environment</dt>
                <dd>
                  {b.environment} {unsure("environment")}
                </dd>
                <dt className="text-muted-foreground">Module</dt>
                <dd>{modules.find((m) => m.id === b.module_id)?.name ?? "—"}</dd>
                {b.preconditions.length > 0 && (
                  <>
                    <dt className="text-muted-foreground">Preconditions</dt>
                    <dd>
                      <Lines lines={b.preconditions} /> {unsure("preconditions")}
                    </dd>
                  </>
                )}
                <dt className="text-muted-foreground">Steps to reproduce</dt>
                <dd>
                  <Lines lines={b.steps} ordered /> {unsure("steps")}
                </dd>
                <dt className="text-muted-foreground">Expected result</dt>
                <dd>
                  {b.expected_result} {unsure("expected_result")}
                </dd>
                <dt className="text-muted-foreground">Actual result</dt>
                <dd>
                  {b.actual_result} {unsure("actual_result")}
                </dd>
                {b.suggested_root_cause && (
                  <>
                    <dt className="text-muted-foreground">Suggested root cause</dt>
                    <dd>{b.suggested_root_cause}</dd>
                  </>
                )}
              </dl>
              {b.attachments.length > 0 && (
                <section className="grid gap-1">
                  <h3 className="font-medium">Evidence</h3>
                  {b.attachments.map((a) => (
                    <button key={a.id} className="flex items-center gap-2 text-left text-primary hover:underline" onClick={() => openAttachment(a.id)}>
                      <Paperclip className="size-4" />
                      {a.filename} <span className="text-xs text-muted-foreground">{formatBytes(a.size_bytes)}</span>
                    </button>
                  ))}
                </section>
              )}
              {b.source_refs.length > 0 && (
                <section className="grid gap-2">
                  <h3 className="font-medium">Project sources used</h3>
                  <EvidenceList refs={b.source_refs} />
                </section>
              )}
            </div>
          ))
        )}
        {bugId && <CommentsPanel projectId={projectId} entityType="bug_report" entityId={bugId} canAssign={canEdit} />}
      </DialogContent>
    </Dialog>
  );
}
