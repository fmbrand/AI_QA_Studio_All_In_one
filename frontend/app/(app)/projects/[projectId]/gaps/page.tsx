"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { ClipboardCheck, Search, Sparkles } from "lucide-react";
import { useDeferredValue, useState } from "react";
import { toast } from "sonner";

import { useCurrentProject } from "@/components/project/project-context";
import { GapDialog } from "@/components/qa/gap-dialog";
import { JobPanel } from "@/components/qa/job-panel";
import { ConfirmedBadge, GapStatusBadge, PriorityBadge } from "@/components/shared/badges";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Field, Input, Select, Textarea } from "@/components/ui/form";
import { EmptyState, ErrorState, LoadingRows } from "@/components/ui/states";
import { Table, TBody, TD, TH, THead, TR } from "@/components/ui/table";
import { api, errorMessage } from "@/lib/api";
import { keys, useAIStatus, useGaps, useJobs, useModules } from "@/lib/queries";
import type { Gap, GapRunResult, GapStatus, Job } from "@/lib/types";
import { GAP_CATEGORY_LABELS, GAP_STATUS_LABELS, PRIORITY_LABELS } from "@/lib/utils";

function RunDialog({ projectId, open, onOpenChange, onStarted }: {
  projectId: string;
  open: boolean;
  onOpenChange: (open: boolean) => void;
  onStarted: (job: Job) => void;
}) {
  const modules = useModules(projectId);
  const [picked, setPicked] = useState<Set<string>>(new Set());
  const [includeDesigns, setIncludeDesigns] = useState(true);
  const [instructions, setInstructions] = useState("");
  const start = useMutation({
    mutationFn: () =>
      api.post<{ job: Job }>(`/projects/${projectId}/gap-analysis`, {
        module_ids: [...picked],
        include_designs: includeDesigns,
        instructions: instructions.trim() || null,
      }),
    onSuccess: (res) => {
      onStarted(res.job);
      onOpenChange(false);
      toast.success("Gap analysis started");
    },
    onError: (err) => toast.error(errorMessage(err)),
  });
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Run gap analysis</DialogTitle>
          <DialogDescription>
            The model compares approved requirements, approved designs and your documents, module by module. Every gap
            must quote its evidence; anything it cannot back up is discarded.
          </DialogDescription>
        </DialogHeader>
        <fieldset className="grid max-h-56 gap-2 overflow-y-auto">
          <legend className="mb-2 text-sm font-medium">Modules (none selected = whole project)</legend>
          {modules.data?.map((m) => (
            <label key={m.id} className="flex items-center gap-2 rounded-md border px-3 py-2 text-sm">
              <input
                type="checkbox"
                checked={picked.has(m.id)}
                onChange={(e) =>
                  setPicked((s) => {
                    const next = new Set(s);
                    if (e.target.checked) next.add(m.id);
                    else next.delete(m.id);
                    return next;
                  })
                }
              />
              {m.name}
            </label>
          ))}
        </fieldset>
        <label className="flex items-center gap-2 text-sm">
          <input type="checkbox" checked={includeDesigns} onChange={(e) => setIncludeDesigns(e.target.checked)} />
          Include approved design analyses
        </label>
        <Field label="Instructions (optional)" htmlFor="gap-instructions">
          <Textarea id="gap-instructions" rows={2} maxLength={2000} value={instructions} onChange={(e) => setInstructions(e.target.value)} />
        </Field>
        <DialogFooter>
          <Button variant="outline" onClick={() => onOpenChange(false)}>
            Cancel
          </Button>
          <Button loading={start.isPending} onClick={() => start.mutate()}>
            <Sparkles />
            Run analysis
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

export default function GapsPage() {
  const { project, canEdit } = useCurrentProject();
  const queryClient = useQueryClient();
  const modules = useModules(project.id);
  const ai = useAIStatus();
  const jobs = useJobs(project.id);
  const [filters, setFilters] = useState({ status: "", priority: "", basis: "", category: "", module_id: "" });
  const [search, setSearch] = useState("");
  const q = useDeferredValue(search.trim());
  const gaps = useGaps(project.id, { ...filters, q });
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [open, setOpen] = useState<Gap | null>(null);
  const [running, setRunning] = useState(false);
  const [startedJob, setStartedJob] = useState<string | null>(null);
  const [dismissed, setDismissed] = useState<string | null>(null);
  const aiReady = ai.data?.llm.configured ?? false;
  const panelJob = startedJob ?? jobs.data?.find((j) => j.kind === "gap_analysis")?.id ?? null;
  const rows = gaps.data ?? [];
  const moduleName = (id: string | null) => modules.data?.find((m) => m.id === id)?.name ?? "No module";

  const bulk = useMutation({
    mutationFn: (status: GapStatus) =>
      api.post<{ changed: string[]; stale: string[] }>(`/projects/${project.id}/gaps/bulk-status`, {
        items: rows.filter((r) => selected.has(r.id)).map((r) => ({ id: r.id, version: r.version })),
        status,
      }),
    onSuccess: (res) => {
      setSelected(new Set());
      queryClient.invalidateQueries({ queryKey: ["project", project.id, "gaps"] });
      toast.success(`${res.changed.length} gap(s) updated`);
      if (res.stale.length) toast.warning(`${res.stale.length} skipped because they changed since you loaded the list`);
    },
    onError: (err) => toast.error(errorMessage(err)),
  });
  const setFilter = (key: keyof typeof filters) => (e: React.ChangeEvent<HTMLSelectElement>) => {
    setSelected(new Set());
    setFilters((f) => ({ ...f, [key]: e.target.value }));
  };
  const options = (labels: Record<string, string>) =>
    Object.entries(labels).map(([v, l]) => (
      <option key={v} value={v}>
        {l}
      </option>
    ));

  return (
    <>
      {ai.data && !aiReady && canEdit && (
        <p className="mb-4 rounded-md border px-3 py-2 text-sm text-muted-foreground">
          Gap analysis needs a language model. An administrator can enable it with{" "}
          <code className="font-mono">LLM_PROVIDER</code> in the backend settings.
        </p>
      )}
      {panelJob && panelJob !== dismissed && (
        <JobPanel
          projectId={project.id}
          jobId={panelJob}
          running="Analysing gaps…"
          refresh={["gaps"]}
          done={(r) => {
            const s = r as unknown as GapRunResult;
            return (
              <>
                {s.created} new gap{s.created === 1 ? "" : "s"} to review
                <span className="block text-xs font-normal text-muted-foreground">
                  {s.discarded_unevidenced > 0 && `${s.discarded_unevidenced} discarded without evidence. `}
                  {s.merged_duplicates > 0 && `${s.merged_duplicates} repeats merged. `}
                  {s.possible_duplicates > 0 && `${s.possible_duplicates} flagged as similar to existing gaps. `}
                  {s.model_calls} model call{s.model_calls === 1 ? "" : "s"}.
                </span>
              </>
            );
          }}
          onDismiss={() => {
            setDismissed(panelJob);
            setStartedJob(null);
          }}
        />
      )}
      <div className="mb-4 flex flex-col gap-3 xl:flex-row xl:items-center xl:justify-between">
        <div className="flex flex-col gap-2 sm:flex-row sm:flex-wrap">
          <div className="relative">
            <Search className="pointer-events-none absolute left-2.5 top-2.5 size-4 text-muted-foreground" />
            <Input
              aria-label="Search gaps"
              placeholder="Search key or text"
              className="pl-8 sm:w-52"
              value={search}
              onChange={(e) => {
                setSelected(new Set());
                setSearch(e.target.value);
              }}
            />
          </div>
          <Select aria-label="Filter by status" className="sm:w-36" value={filters.status} onChange={setFilter("status")}>
            <option value="">All statuses</option>
            {options(GAP_STATUS_LABELS)}
          </Select>
          <Select aria-label="Filter by priority" className="sm:w-36" value={filters.priority} onChange={setFilter("priority")}>
            <option value="">All priorities</option>
            {options(PRIORITY_LABELS)}
          </Select>
          <Select aria-label="Filter by basis" className="sm:w-36" value={filters.basis} onChange={setFilter("basis")}>
            <option value="">Confirmed + assumed</option>
            <option value="confirmed">Confirmed</option>
            <option value="assumption">Assumption</option>
          </Select>
          <Select aria-label="Filter by category" className="sm:w-48" value={filters.category} onChange={setFilter("category")}>
            <option value="">All categories</option>
            {options(GAP_CATEGORY_LABELS)}
          </Select>
          <Select aria-label="Filter by module" className="sm:w-40" value={filters.module_id} onChange={setFilter("module_id")}>
            <option value="">All modules</option>
            {modules.data?.map((m) => (
              <option key={m.id} value={m.id}>
                {m.name}
              </option>
            ))}
          </Select>
        </div>
        {canEdit && (
          <Button onClick={() => setRunning(true)} disabled={!aiReady} title={aiReady ? undefined : "No language model is configured"}>
            <Sparkles />
            Run gap analysis
          </Button>
        )}
      </div>
      {canEdit && selected.size > 0 && (
        <div className="mb-3 flex flex-wrap items-center gap-2 rounded-md border bg-muted/40 px-3 py-2 text-sm">
          <span>{selected.size} selected</span>
          {(["under_review", "accepted", "rejected", "resolved"] as GapStatus[]).map((s) => (
            <Button key={s} size="sm" variant="outline" loading={bulk.isPending && bulk.variables === s} onClick={() => bulk.mutate(s)}>
              {GAP_STATUS_LABELS[s]}
            </Button>
          ))}
          <Button size="sm" variant="ghost" onClick={() => setSelected(new Set())}>
            Clear
          </Button>
        </div>
      )}
      {gaps.isPending ? (
        <LoadingRows />
      ) : gaps.isError ? (
        <ErrorState error={gaps.error} onRetry={() => gaps.refetch()} />
      ) : rows.length === 0 ? (
        <EmptyState
          icon={ClipboardCheck}
          title="No gaps found"
          description="Approve requirements and design analyses, then run a gap analysis. Each gap comes with its evidence."
        />
      ) : (
        <Table>
          <THead>
            <TR>
              {canEdit && (
                <TH className="w-8">
                  <input
                    type="checkbox"
                    aria-label="Select all"
                    checked={rows.every((r) => selected.has(r.id))}
                    onChange={(e) => setSelected(e.target.checked ? new Set(rows.map((r) => r.id)) : new Set())}
                  />
                </TH>
              )}
              <TH className="w-24">Key</TH>
              <TH>Gap</TH>
              <TH className="hidden md:table-cell">Priority</TH>
              <TH className="hidden lg:table-cell">Basis</TH>
              <TH>Status</TH>
            </TR>
          </THead>
          <TBody>
            {rows.map((g) => (
              <TR key={g.id}>
                {canEdit && (
                  <TD>
                    <input
                      type="checkbox"
                      aria-label={`Select ${g.key}`}
                      checked={selected.has(g.id)}
                      onChange={(e) =>
                        setSelected((s) => {
                          const next = new Set(s);
                          if (e.target.checked) next.add(g.id);
                          else next.delete(g.id);
                          return next;
                        })
                      }
                    />
                  </TD>
                )}
                <TD className="font-mono text-xs">{g.key}</TD>
                <TD className="max-w-lg">
                  <button className="text-left font-medium hover:underline" onClick={() => setOpen(g)}>
                    {g.title}
                  </button>
                  <span className="block text-xs text-muted-foreground">
                    {GAP_CATEGORY_LABELS[g.category]} · {moduleName(g.module_id)} · {g.evidence.length} source(s)
                    {g.possible_duplicate_key && ` · similar to ${g.possible_duplicate_key}`}
                  </span>
                </TD>
                <TD className="hidden md:table-cell">
                  <PriorityBadge priority={g.priority} />
                </TD>
                <TD className="hidden lg:table-cell">
                  <ConfirmedBadge basis={g.basis} />
                </TD>
                <TD>
                  <GapStatusBadge status={g.status} />
                </TD>
              </TR>
            ))}
          </TBody>
        </Table>
      )}
      <RunDialog
        projectId={project.id}
        open={running}
        onOpenChange={setRunning}
        onStarted={(job) => {
          setDismissed(null);
          setStartedJob(job.id);
          queryClient.invalidateQueries({ queryKey: keys.jobs(project.id) });
        }}
      />
      {open && (
        <GapDialog key={open.id} projectId={project.id} gap={open} modules={modules.data ?? []} canEdit={canEdit} onClose={() => setOpen(null)} />
      )}
    </>
  );
}
