"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, Bot, Plus, Sparkles } from "lucide-react";
import { useRef, useState } from "react";
import { toast } from "sonner";

import { ScriptDialog } from "@/components/automation/script-dialog";
import { JobPanel } from "@/components/qa/job-panel";
import { RequirementStatusBadge } from "@/components/shared/badges";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Field, Input, Select, Textarea } from "@/components/ui/form";
import { EmptyState, ErrorState, LoadingRows } from "@/components/ui/states";
import { Table, TBody, TD, TH, THead, TR } from "@/components/ui/table";
import { api, errorMessage } from "@/lib/api";
import { keys, useAIStatus, useEnvironments, useScripts, useTestCases } from "@/lib/queries";
import type { AutomationRun, Job, ScriptDetail } from "@/lib/types";
import { timeAgo } from "@/lib/utils";

const newKey = () => crypto.randomUUID?.() ?? `${Date.now()}-${Math.random().toString(36).slice(2)}`;

const starter = (key: string, title: string) => `import { test, expect } from "@studio/base";

test("${key} ${title.replaceAll('"', "'")}", async ({ page }) => {
  await page.goto("/");
  // Steps and assertions for the expected result.
  await expect(page).toHaveTitle(/.+/);
});
`;

function CasePicker({ projectId, picked, onChange }: { projectId: string; picked: Set<string>; onChange: (s: Set<string>) => void }) {
  const cases = useTestCases(projectId, { status: "approved" });
  if (cases.isPending) return <LoadingRows rows={2} />;
  if (!cases.data?.length)
    return <p className="rounded-md border border-dashed px-3 py-4 text-sm text-muted-foreground">No approved test cases yet. Approve some in Test cases first.</p>;
  return (
    <fieldset className="grid max-h-56 gap-1 overflow-y-auto rounded-md border p-2">
      <legend className="px-1 text-sm font-medium">Approved test cases</legend>
      {cases.data.map((c) => (
        <label key={c.id} className="flex items-center gap-2 text-sm">
          <input type="checkbox" checked={picked.has(c.id)} onChange={(e) => {
            const next = new Set(picked);
            if (e.target.checked) next.add(c.id);
            else next.delete(c.id);
            onChange(next);
          }} />
          <span className="font-mono text-xs">{c.key}</span>
          <span className="truncate">{c.current.title}</span>
        </label>
      ))}
    </fieldset>
  );
}

function GenerateDialog({ projectId, onClose, onStarted }: { projectId: string; onClose: () => void; onStarted: (job: Job) => void }) {
  const envs = useEnvironments(projectId);
  const [picked, setPicked] = useState<Set<string>>(new Set());
  const [envId, setEnvId] = useState("");
  const [name, setName] = useState("");
  const [instructions, setInstructions] = useState("");
  const idem = useRef(newKey());
  const start = useMutation({
    mutationFn: () => api.post<Job>(`/projects/${projectId}/automation/generate`,
      { test_case_ids: [...picked], environment_id: envId || null, name: name.trim() || null, instructions: instructions.trim() || null },
      { "Idempotency-Key": idem.current }),
    onSuccess: (job) => {
      onStarted(job);
      onClose();
      toast.success("Generating scripts. They arrive as a draft for review.");
    },
    onError: (err) => toast.error(errorMessage(err)),
  });
  return (
    <Dialog open onOpenChange={(open) => !open && onClose()}>
      <DialogContent wide>
        <DialogHeader>
          <DialogTitle>Generate Playwright scripts</DialogTitle>
          <DialogDescription>
            TypeScript with page objects, locators, assertions, test data and fixtures, from approved test cases, approved
            design analyses and locators found by explore sessions. Nothing runs until a person approves the script.
          </DialogDescription>
        </DialogHeader>
        <CasePicker projectId={projectId} picked={picked} onChange={setPicked} />
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="Environment (optional)" htmlFor="gen-env" hint="Tells the AI which secrets exist; values are never sent.">
            <Select id="gen-env" value={envId} onChange={(e) => setEnvId(e.target.value)}>
              <option value="">None</option>
              {envs.data?.map((e) => <option key={e.id} value={e.id}>{e.name}</option>)}
            </Select>
          </Field>
          <Field label="Suite name (optional)" htmlFor="gen-name">
            <Input id="gen-name" maxLength={200} value={name} onChange={(e) => setName(e.target.value)} />
          </Field>
        </div>
        <Field label="Instructions (optional)" htmlFor="gen-inst">
          <Textarea id="gen-inst" rows={2} maxLength={2000} value={instructions} onChange={(e) => setInstructions(e.target.value)} />
        </Field>
        <DialogFooter>
          <Button variant="outline" onClick={onClose}>Cancel</Button>
          <Button disabled={picked.size === 0 || picked.size > 30} loading={start.isPending} onClick={() => start.mutate()}>
            <Sparkles />
            Generate for {picked.size || ""} test case{picked.size === 1 ? "" : "s"}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

function ManualDialog({ projectId, onClose, onCreated }: { projectId: string; onClose: () => void; onCreated: (s: ScriptDetail) => void }) {
  const cases = useTestCases(projectId, { status: "approved" });
  const [picked, setPicked] = useState<Set<string>>(new Set());
  const [name, setName] = useState("");
  const create = useMutation({
    mutationFn: () => {
      const chosen = (cases.data ?? []).filter((c) => picked.has(c.id));
      const files = chosen.length
        ? chosen.map((c) => ({ path: `tests/${c.key.toLowerCase()}.spec.ts`, content: starter(c.key, c.current.title) }))
        : [{ path: "tests/example.spec.ts", content: starter("TC_000", "Verify that the home page opens") }];
      return api.post<ScriptDetail>(`/projects/${projectId}/automation/scripts`, { name: name.trim(), test_case_ids: [...picked], files });
    },
    onSuccess: (s) => {
      onCreated(s);
      onClose();
    },
    onError: (err) => toast.error(errorMessage(err)),
  });
  return (
    <Dialog open onOpenChange={(open) => !open && onClose()}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Write a script</DialogTitle>
          <DialogDescription>Starts one spec file per test case from a template that already follows the sandbox rules.</DialogDescription>
        </DialogHeader>
        <Field label="Name" htmlFor="man-name" required>
          <Input id="man-name" required maxLength={200} value={name} onChange={(e) => setName(e.target.value)} />
        </Field>
        <CasePicker projectId={projectId} picked={picked} onChange={setPicked} />
        <DialogFooter>
          <Button variant="outline" onClick={onClose}>Cancel</Button>
          <Button disabled={!name.trim()} loading={create.isPending} onClick={() => create.mutate()}>Create</Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

export function ScriptsPanel({ projectId, canEdit, onRunStarted }: { projectId: string; canEdit: boolean; onRunStarted: (run: AutomationRun) => void }) {
  const queryClient = useQueryClient();
  const scripts = useScripts(projectId);
  const ai = useAIStatus();
  const [dialog, setDialog] = useState<"generate" | "manual" | null>(null);
  const [openId, setOpenId] = useState<string | null>(null);
  const [job, setJob] = useState<string | null>(null);
  const aiReady = ai.data?.llm.configured ?? false;
  const rows = scripts.data ?? [];
  return (
    <section className="grid gap-3">
      {job && (
        <JobPanel projectId={projectId} jobId={job} running="Writing Playwright scripts…" refresh={["scripts"]}
          done={(r) => (
            <>
              <button className="hover:underline" onClick={() => setOpenId(r.script_id as string)}>{r.key as string} is ready for review</button>
              <span className="block text-xs font-normal text-muted-foreground">
                {r.files as number} file(s){(r.violations as number) > 0 && `, ${r.violations as number} safety issue(s) to fix`}
                {(r.uncovered as string[]).length > 0 && `, no test for ${(r.uncovered as string[]).join(", ")}`}
              </span>
            </>
          )}
          onDismiss={() => setJob(null)} />
      )}
      {canEdit && (
        <div className="flex justify-end gap-2">
          <Button variant="outline" onClick={() => setDialog("manual")}>
            <Plus />
            Write script
          </Button>
          <Button disabled={!aiReady} title={aiReady ? undefined : "No language model is configured"} onClick={() => setDialog("generate")}>
            <Sparkles />
            Generate with AI
          </Button>
        </div>
      )}
      {scripts.isPending ? (
        <LoadingRows />
      ) : scripts.isError ? (
        <ErrorState error={scripts.error} onRetry={() => scripts.refetch()} />
      ) : rows.length === 0 ? (
        <EmptyState icon={Bot} title="No scripts yet" description="Generate Playwright scripts from approved test cases, or write one yourself." />
      ) : (
        <Table>
          <THead>
            <TR>
              <TH className="w-24">Key</TH>
              <TH>Script</TH>
              <TH className="hidden md:table-cell">Test cases</TH>
              <TH>Status</TH>
            </TR>
          </THead>
          <TBody>
            {rows.map((s) => (
              <TR key={s.id}>
                <TD className="font-mono text-xs">{s.key}</TD>
                <TD>
                  <button className="text-left font-medium hover:underline" onClick={() => setOpenId(s.id)}>{s.name}</button>
                  <span className="flex flex-wrap items-center gap-x-2 text-xs text-muted-foreground">
                    v{s.current_version_no}
                    {s.approved_version_no && s.approved_version_no !== s.current_version_no && <span>v{s.approved_version_no} approved</span>}
                    {s.violation_count > 0 && (
                      <span className="inline-flex items-center gap-1 text-destructive">
                        <AlertTriangle className="size-3" />
                        {s.violation_count} safety issue(s)
                      </span>
                    )}
                    <span>{timeAgo(s.updated_at)}</span>
                  </span>
                </TD>
                <TD className="hidden text-xs md:table-cell">{s.test_cases.map((t) => t.key).join(", ") || "—"}</TD>
                <TD><RequirementStatusBadge status={s.status} /></TD>
              </TR>
            ))}
          </TBody>
        </Table>
      )}
      {dialog === "generate" && (
        <GenerateDialog projectId={projectId} onClose={() => setDialog(null)} onStarted={(j) => {
          setJob(j.id);
          queryClient.invalidateQueries({ queryKey: keys.jobs(projectId) });
        }} />
      )}
      {dialog === "manual" && (
        <ManualDialog projectId={projectId} onClose={() => setDialog(null)} onCreated={(s) => {
          queryClient.invalidateQueries({ queryKey: ["project", projectId, "scripts"] });
          setOpenId(s.id);
        }} />
      )}
      <ScriptDialog projectId={projectId} scriptId={openId} canEdit={canEdit} onClose={() => setOpenId(null)}
        onRunStarted={(r) => {
          setOpenId(null);
          onRunStarted(r);
        }} />
    </section>
  );
}
