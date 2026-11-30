"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, Download, ListChecks, Plus, Search, Sparkles } from "lucide-react";
import { useDeferredValue, useState } from "react";
import { toast } from "sonner";

import { useCurrentProject } from "@/components/project/project-context";
import { GenerateDialog } from "@/components/qa/generate-dialog";
import { JobPanel } from "@/components/qa/job-panel";
import { TestCaseDialog } from "@/components/qa/test-case-dialog";
import { TestCaseForm } from "@/components/qa/test-case-form";
import { RequirementStatusBadge } from "@/components/shared/badges";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuLabel, DropdownMenuSeparator, DropdownMenuTrigger } from "@/components/ui/dropdown-menu";
import { Input, Select } from "@/components/ui/form";
import { EmptyState, ErrorState, LoadingRows } from "@/components/ui/states";
import { Table, TBody, TD, TH, THead, TR } from "@/components/ui/table";
import { api, download, errorMessage } from "@/lib/api";
import { keys, useAIStatus, useJobs, useModules, useRequirements, useTestCases } from "@/lib/queries";
import type { GenerationResult, Job, TestCaseDetail } from "@/lib/types";
import { PRIORITY_LABELS, REQUIREMENT_STATUS_LABELS, TEST_TYPE_LABELS } from "@/lib/utils";

export default function TestCasesPage() {
  const { project, canEdit } = useCurrentProject();
  const queryClient = useQueryClient();
  const modules = useModules(project.id);
  const requirements = useRequirements(project.id);
  const ai = useAIStatus();
  const jobs = useJobs(project.id);
  const [filters, setFilters] = useState({ status: "", module_id: "", test_type: "", priority: "" });
  const [search, setSearch] = useState("");
  const q = useDeferredValue(search.trim());
  const cases = useTestCases(project.id, { ...filters, q });
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [openId, setOpenId] = useState<string | null>(null);
  const [creating, setCreating] = useState(false);
  const [generating, setGenerating] = useState(false);
  const [startedJob, setStartedJob] = useState<string | null>(null);
  const [dismissed, setDismissed] = useState<string | null>(null);
  const aiReady = ai.data?.llm.configured ?? false;
  const panelJob = startedJob ?? jobs.data?.find((j) => j.kind === "test_case_generation")?.id ?? null;
  const rows = cases.data ?? [];
  const moduleName = (id: string | null) => modules.data?.find((m) => m.id === id)?.name ?? "";
  const refresh = () => {
    queryClient.invalidateQueries({ queryKey: ["project", project.id, "test-cases"] });
    queryClient.invalidateQueries({ queryKey: keys.dashboard });
  };

  const bulk = useMutation({
    mutationFn: (status: "approved" | "rejected") =>
      api.post<{ changed: string[]; stale: string[] }>(`/projects/${project.id}/test-cases/bulk-status`, {
        items: rows.filter((r) => selected.has(r.id)).map((r) => ({ id: r.id, version: r.current_version_no })),
        status,
      }),
    onSuccess: (res, status) => {
      setSelected(new Set());
      refresh();
      toast.success(`${res.changed.length} test case(s) ${status}`);
      if (res.stale.length) toast.warning(`${res.stale.length} skipped because they changed since you loaded the list`);
    },
    onError: (err) => toast.error(errorMessage(err)),
  });
  const exportAs = async (format: "xlsx" | "csv" | "pdf", columns: "default" | "extended") => {
    try {
      // Exports what the filters show, so a reviewer can export only approved cases.
      await download(`/projects/${project.id}/test-cases/export`, {
        format,
        columns,
        status: filters.status || null,
        module_id: filters.module_id || null,
        test_type: filters.test_type || null,
        q: q || null,
      });
    } catch (err) {
      toast.error(errorMessage(err));
    }
  };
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
          AI generation is off because no language model is configured. You can still write, review and export test
          cases by hand.
        </p>
      )}
      {panelJob && panelJob !== dismissed && (
        <JobPanel
          projectId={project.id}
          jobId={panelJob}
          running="Generating test cases…"
          refresh={["test-cases"]}
          done={(r) => {
            const s = r as unknown as GenerationResult;
            const dropped = s.discarded_uncited + s.discarded_format + s.discarded_unanchored;
            return (
              <>
                {s.created} draft test case{s.created === 1 ? "" : "s"} ready for review
                <span className="block text-xs font-normal text-muted-foreground">
                  {dropped > 0 && `${dropped} dropped (uncited, wrong title format, or backed only by loose document text). `}
                  {s.merged_duplicates > 0 && `${s.merged_duplicates} repeats merged. `}
                  {s.possible_duplicates > 0 && `${s.possible_duplicates} flagged as similar to existing cases.`}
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
              aria-label="Search test cases"
              placeholder="Search TC ID or text"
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
            {options(REQUIREMENT_STATUS_LABELS)}
          </Select>
          <Select aria-label="Filter by module" className="sm:w-40" value={filters.module_id} onChange={setFilter("module_id")}>
            <option value="">All modules</option>
            {modules.data?.map((m) => (
              <option key={m.id} value={m.id}>
                {m.name}
              </option>
            ))}
          </Select>
          <Select aria-label="Filter by type" className="sm:w-36" value={filters.test_type} onChange={setFilter("test_type")}>
            <option value="">All types</option>
            {options(TEST_TYPE_LABELS)}
          </Select>
          <Select aria-label="Filter by priority" className="sm:w-36" value={filters.priority} onChange={setFilter("priority")}>
            <option value="">All priorities</option>
            {options(PRIORITY_LABELS)}
          </Select>
        </div>
        <div className="flex flex-wrap gap-2">
          <DropdownMenu>
            <DropdownMenuTrigger asChild>
              <Button variant="outline" disabled={rows.length === 0}>
                <Download />
                Export
              </Button>
            </DropdownMenuTrigger>
            <DropdownMenuContent align="end">
              <DropdownMenuLabel>TC ID · Module · Title · Expected Result</DropdownMenuLabel>
              <DropdownMenuItem onSelect={() => exportAs("xlsx", "default")}>Excel (.xlsx)</DropdownMenuItem>
              <DropdownMenuItem onSelect={() => exportAs("csv", "default")}>CSV</DropdownMenuItem>
              <DropdownMenuItem onSelect={() => exportAs("pdf", "default")}>PDF</DropdownMenuItem>
              <DropdownMenuSeparator />
              <DropdownMenuLabel>With steps, type, priority and sources</DropdownMenuLabel>
              <DropdownMenuItem onSelect={() => exportAs("xlsx", "extended")}>Excel (.xlsx), extended</DropdownMenuItem>
              <DropdownMenuItem onSelect={() => exportAs("csv", "extended")}>CSV, extended</DropdownMenuItem>
            </DropdownMenuContent>
          </DropdownMenu>
          {canEdit && (
            <>
              <Button variant="outline" onClick={() => setCreating(true)}>
                <Plus />
                Add test case
              </Button>
              <Button onClick={() => setGenerating(true)} disabled={!aiReady} title={aiReady ? undefined : "No language model is configured"}>
                <Sparkles />
                Generate with AI
              </Button>
            </>
          )}
        </div>
      </div>
      {canEdit && selected.size > 0 && (
        <div className="mb-3 flex items-center gap-2 rounded-md border bg-muted/40 px-3 py-2 text-sm">
          <span>{selected.size} selected</span>
          <Button size="sm" loading={bulk.isPending && bulk.variables === "approved"} onClick={() => bulk.mutate("approved")}>
            Approve
          </Button>
          <Button size="sm" variant="outline" loading={bulk.isPending && bulk.variables === "rejected"} onClick={() => bulk.mutate("rejected")}>
            Reject
          </Button>
          <Button size="sm" variant="ghost" onClick={() => setSelected(new Set())}>
            Clear
          </Button>
        </div>
      )}
      {cases.isPending ? (
        <LoadingRows />
      ) : cases.isError ? (
        <ErrorState error={cases.error} onRetry={() => cases.refetch()} />
      ) : rows.length === 0 ? (
        <EmptyState
          icon={ListChecks}
          title="No test cases yet"
          description="Generate them from approved requirements and designs, or write them by hand. Each gets a stable TC ID."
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
              <TH className="w-24">TC ID</TH>
              <TH className="hidden md:table-cell">Module</TH>
              <TH>Title</TH>
              <TH className="hidden lg:table-cell">Expected Result</TH>
              <TH>Status</TH>
            </TR>
          </THead>
          <TBody>
            {rows.map((r) => (
              <TR key={r.id}>
                {canEdit && (
                  <TD>
                    <input
                      type="checkbox"
                      aria-label={`Select ${r.key}`}
                      checked={selected.has(r.id)}
                      onChange={(e) =>
                        setSelected((s) => {
                          const next = new Set(s);
                          if (e.target.checked) next.add(r.id);
                          else next.delete(r.id);
                          return next;
                        })
                      }
                    />
                  </TD>
                )}
                <TD className="font-mono text-xs">{r.key}</TD>
                <TD className="hidden md:table-cell">{moduleName(r.current.module_id)}</TD>
                <TD className="max-w-md">
                  <button className="text-left font-medium hover:underline" onClick={() => setOpenId(r.id)}>
                    {r.current.title}
                  </button>
                  {r.possible_duplicate_key && (
                    <span className="flex items-center gap-1 text-xs text-muted-foreground">
                      <AlertTriangle className="size-3" />
                      similar to {r.possible_duplicate_key}
                    </span>
                  )}
                </TD>
                <TD className="hidden max-w-sm lg:table-cell">{r.current.expected_result}</TD>
                <TD>
                  <RequirementStatusBadge status={r.status} />
                </TD>
              </TR>
            ))}
          </TBody>
        </Table>
      )}
      <Dialog open={creating} onOpenChange={setCreating}>
        <DialogContent wide>
          <DialogHeader>
            <DialogTitle>Add test case</DialogTitle>
            <DialogDescription>It gets the next TC ID and starts as a draft.</DialogDescription>
          </DialogHeader>
          <TestCaseForm
            modules={modules.data ?? []}
            requirements={requirements.data ?? []}
            submitLabel="Add test case"
            onCancel={() => setCreating(false)}
            onSubmit={async (input) => {
              const created = await api.post<TestCaseDetail>(`/projects/${project.id}/test-cases`, input);
              refresh();
              toast.success(`Added ${created.key}`);
              setCreating(false);
            }}
          />
        </DialogContent>
      </Dialog>
      <GenerateDialog
        projectId={project.id}
        open={generating}
        onOpenChange={setGenerating}
        onStarted={(job: Job) => {
          setDismissed(null);
          setStartedJob(job.id);
          queryClient.invalidateQueries({ queryKey: keys.jobs(project.id) });
        }}
      />
      <TestCaseDialog projectId={project.id} caseId={openId} modules={modules.data ?? []} requirements={requirements.data ?? []} canEdit={canEdit} onClose={() => setOpenId(null)} />
    </>
  );
}
