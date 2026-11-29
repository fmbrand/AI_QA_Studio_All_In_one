"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Bug, Sparkles } from "lucide-react";
import { useRef, useState } from "react";
import { toast } from "sonner";

import { useCurrentProject } from "@/components/project/project-context";
import { BugDialog } from "@/components/qa/bug-dialog";
import { BugStatusBadge, SeverityBadge } from "@/components/shared/badges";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Field, Input, Select, Textarea } from "@/components/ui/form";
import { EmptyState, ErrorState, LoadingRows } from "@/components/ui/states";
import { Table, TBody, TD, TH, THead, TR } from "@/components/ui/table";
import { api, errorMessage } from "@/lib/api";
import { useAIStatus, useBugs, useModules } from "@/lib/queries";
import type { BugReport, Job } from "@/lib/types";
import { timeAgo } from "@/lib/utils";

const EVIDENCE_TYPES = ".png,.jpg,.jpeg,.webp,.mp4,.mov,.webm";
const EMPTY = { title: "", module_id: "", platform: "", device: "", actual: "", notes: "", style: "professional" };

export default function BugsPage() {
  const { project, canEdit } = useCurrentProject();
  const queryClient = useQueryClient();
  const modules = useModules(project.id);
  const ai = useAIStatus();
  const bugs = useBugs(project.id);
  const [v, setV] = useState(EMPTY);
  const [files, setFiles] = useState<File[]>([]);
  const [openId, setOpenId] = useState<string | null>(null);
  const fileInput = useRef<HTMLInputElement>(null);
  const aiReady = ai.data?.llm.configured ?? false;
  const set = (k: keyof typeof v) => (e: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement | HTMLSelectElement>) =>
    setV({ ...v, [k]: e.target.value });

  const generate = useMutation({
    mutationFn: () => {
      const form = new FormData();
      for (const [k, val] of Object.entries(v)) if (val.trim()) form.append(k, val.trim());
      for (const f of files) form.append("files", f);
      return api.upload<{ bug: BugReport; job: Job }>(`/projects/${project.id}/bugs/generate`, form);
    },
    onSuccess: (res) => {
      setV(EMPTY);
      setFiles([]);
      queryClient.invalidateQueries({ queryKey: ["project", project.id, "bugs"] });
      setOpenId(res.bug.id);
    },
    onError: (err) => toast.error(errorMessage(err)),
  });
  const rows = bugs.data ?? [];

  return (
    <div className="grid gap-4 lg:grid-cols-[24rem_minmax(0,1fr)]">
      {canEdit && (
        <Card className="self-start">
          <CardHeader>
            <CardTitle className="text-base">New bug report</CardTitle>
            <CardDescription>
              Only the title is required. Anything you do not give is marked “needs confirmation”, and steps are never
              invented as if you had reported them.
            </CardDescription>
          </CardHeader>
          <CardContent>
            {ai.data && !aiReady ? (
              <p className="text-sm text-muted-foreground">
                The generator needs a language model. An administrator can enable it with{" "}
                <code className="font-mono">LLM_PROVIDER</code>.
              </p>
            ) : (
              <form
                className="grid gap-3"
                onSubmit={(e) => {
                  e.preventDefault();
                  generate.mutate();
                }}
              >
                <Field label="Bug title" htmlFor="bug-new-title" required>
                  <Input id="bug-new-title" required minLength={3} maxLength={300} value={v.title} onChange={set("title")} />
                </Field>
                <Field label="Module" htmlFor="bug-new-module">
                  <Select id="bug-new-module" value={v.module_id} onChange={set("module_id")}>
                    <option value="">Not sure</option>
                    {modules.data?.map((m) => (
                      <option key={m.id} value={m.id}>
                        {m.name}
                      </option>
                    ))}
                  </Select>
                </Field>
                <div className="grid grid-cols-2 gap-3">
                  <Field label="Platform" htmlFor="bug-new-platform">
                    <Input id="bug-new-platform" placeholder="Web, Android…" maxLength={80} value={v.platform} onChange={set("platform")} />
                  </Field>
                  <Field label="Device / browser" htmlFor="bug-new-device">
                    <Input id="bug-new-device" maxLength={200} value={v.device} onChange={set("device")} />
                  </Field>
                </div>
                <Field label="What actually happened" htmlFor="bug-new-actual">
                  <Textarea id="bug-new-actual" rows={2} maxLength={5000} value={v.actual} onChange={set("actual")} />
                </Field>
                <Field label="Notes" htmlFor="bug-new-notes" hint="Steps you took, error text, anything else.">
                  <Textarea id="bug-new-notes" rows={2} maxLength={5000} value={v.notes} onChange={set("notes")} />
                </Field>
                <Field label="Style" htmlFor="bug-new-style">
                  <Select id="bug-new-style" value={v.style} onChange={set("style")}>
                    <option value="professional">Professional QA</option>
                    <option value="bug_report">[BUG] report</option>
                  </Select>
                </Field>
                <div className="grid gap-1 text-sm">
                  <input
                    ref={fileInput}
                    type="file"
                    multiple
                    accept={EVIDENCE_TYPES}
                    className="hidden"
                    aria-label="Screenshots or recordings"
                    data-testid="bug-files"
                    onChange={(e) => {
                      setFiles([...(e.target.files ?? [])].slice(0, 10));
                      e.target.value = "";
                    }}
                  />
                  <Button type="button" variant="outline" size="sm" className="justify-self-start" onClick={() => fileInput.current?.click()}>
                    Add screenshots or a recording
                  </Button>
                  {files.map((f) => (
                    <span key={f.name} className="truncate text-xs text-muted-foreground">
                      {f.name}
                    </span>
                  ))}
                </div>
                <Button type="submit" loading={generate.isPending}>
                  <Sparkles />
                  Generate report
                </Button>
              </form>
            )}
          </CardContent>
        </Card>
      )}
      <section className={canEdit ? undefined : "lg:col-span-2"}>
        {bugs.isPending ? (
          <LoadingRows />
        ) : bugs.isError ? (
          <ErrorState error={bugs.error} onRetry={() => bugs.refetch()} />
        ) : rows.length === 0 ? (
          <EmptyState icon={Bug} title="No bug reports yet" description="Generated reports are kept here with their history." />
        ) : (
          <Table>
            <THead>
              <TR>
                <TH className="w-24">Key</TH>
                <TH>Bug</TH>
                <TH className="hidden md:table-cell">Severity</TH>
                <TH>Status</TH>
              </TR>
            </THead>
            <TBody>
              {rows.map((b) => (
                <TR key={b.id}>
                  <TD className="font-mono text-xs">{b.key}</TD>
                  <TD>
                    <button className="text-left font-medium hover:underline" onClick={() => setOpenId(b.id)}>
                      {b.title}
                    </button>
                    <span className="block text-xs text-muted-foreground">
                      {b.priority ?? "No priority"} · {b.needs_confirmation.length} to confirm · {timeAgo(b.updated_at)}
                    </span>
                  </TD>
                  <TD className="hidden md:table-cell">
                    <SeverityBadge severity={b.severity} />
                  </TD>
                  <TD>
                    <BugStatusBadge status={b.status} />
                  </TD>
                </TR>
              ))}
            </TBody>
          </Table>
        )}
      </section>
      <BugDialog projectId={project.id} bugId={openId} modules={modules.data ?? []} canEdit={canEdit} onClose={() => setOpenId(null)} />
    </div>
  );
}
