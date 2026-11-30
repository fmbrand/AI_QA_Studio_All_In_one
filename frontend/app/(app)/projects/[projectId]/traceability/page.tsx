"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, GitCompareArrows, Network } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";

import { useCurrentProject } from "@/components/project/project-context";
import { RequirementStatusBadge } from "@/components/shared/badges";
import { ImpactDialog } from "@/components/trace/impact-dialog";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Select } from "@/components/ui/form";
import { EmptyState, ErrorState, LoadingRows } from "@/components/ui/states";
import { Table, TBody, TD, TH, THead, TR } from "@/components/ui/table";
import { api, errorMessage } from "@/lib/api";
import { useImpactAnalyses, useModules, useRequirementTrace, useTraceability } from "@/lib/queries";
import type { ImpactAnalysis, TraceRow } from "@/lib/types";
import { REQUIREMENT_STATUS_LABELS, timeAgo } from "@/lib/utils";

function Chain({ row }: { row: TraceRow }) {
  const block = (title: string, items: string[]) => (
    <div className="rounded-md border p-2">
      <p className="text-xs font-medium text-muted-foreground">{title} ({items.length})</p>
      {items.length ? <ul className="text-sm">{items.map((i) => <li key={i}>{i}</li>)}</ul> : <p className="text-sm text-muted-foreground">—</p>}
    </div>
  );
  return (
    <div className="grid gap-2 sm:grid-cols-2">
      {block("Design components", row.designs.map((d) => `${d.screen} › ${d.component}`))}
      {block("Gaps", row.gaps.map((g) => `${g.key} ${g.title} (${g.status})`))}
      {block("Test cases", row.test_cases.map((c) => `${c.key} ${c.title} (${c.status}${c.outdated ? `, cites v${c.cited_version}` : ""})`))}
      {block("Bugs", row.bugs.map((b) => `${b.key} ${b.title} (${b.status})`))}
      {block("Automation scripts", row.scripts.map((s) => `${s.key} ${s.name}${s.last_run ? ` — ${s.last_run.key} ${s.last_run.status}` : " — never run"}`))}
    </div>
  );
}

function TraceDialog({ projectId, reqId, canEdit, onClose, onImpact }: { projectId: string; reqId: string | null; canEdit: boolean; onClose: () => void; onImpact: (id: string) => void }) {
  const queryClient = useQueryClient();
  const trace = useRequirementTrace(projectId, reqId);
  const analyses = useImpactAnalyses(projectId, reqId);
  const analyze = useMutation({
    mutationFn: () => api.post<ImpactAnalysis>(`/projects/${projectId}/requirements/${reqId}/impact`, {}),
    onSuccess: (a) => {
      queryClient.invalidateQueries({ queryKey: ["project", projectId, "impact", reqId] });
      onImpact(a.id);
    },
    onError: (err) => toast.error(errorMessage(err)),
  });
  const r = trace.data;
  return (
    <Dialog open={!!reqId} onOpenChange={(open) => !open && onClose()}>
      <DialogContent wide>
        <DialogHeader>
          <DialogTitle className="flex flex-wrap items-center gap-2">
            <span className="font-mono text-sm">{r?.key}</span> {r?.title}
          </DialogTitle>
          <DialogDescription>Everything that traces back to this requirement (version {r?.version}).</DialogDescription>
        </DialogHeader>
        {trace.isPending ? <LoadingRows /> : trace.isError ? <ErrorState error={trace.error} /> : r && (
          <div className="grid gap-3 text-sm">
            {r.outdated_test_cases > 0 && (
              <p className="flex items-center gap-2 rounded-md border border-warning/50 bg-warning/10 px-3 py-2">
                <AlertTriangle className="size-4" />
                {r.outdated_test_cases} test case(s) were written for an older version of this requirement.
              </p>
            )}
            <Chain row={r} />
            <section className="grid gap-2">
              <div className="flex items-center justify-between gap-2">
                <h3 className="font-medium">Change impact</h3>
                {canEdit && r.version > 1 && (
                  <Button size="sm" loading={analyze.isPending} onClick={() => analyze.mutate()}>
                    <GitCompareArrows />
                    Analyse impact of the latest change
                  </Button>
                )}
              </div>
              {r.version === 1 && <p className="text-muted-foreground">This requirement has not changed since version 1.</p>}
              <ul className="grid gap-1">
                {analyses.data?.map((a) => (
                  <li key={a.id}>
                    <button className="text-left hover:underline" onClick={() => onImpact(a.id)}>
                      v{a.from_version} → v{a.to_version} · {a.suggestions.filter((s) => !s.decision).length} open · {timeAgo(a.created_at)}
                    </button>
                  </li>
                ))}
              </ul>
            </section>
          </div>
        )}
      </DialogContent>
    </Dialog>
  );
}

export default function TraceabilityPage() {
  const { project, canEdit } = useCurrentProject();
  const modules = useModules(project.id);
  const [filters, setFilters] = useState({ module_id: "", status: "", uncovered: "" });
  const trace = useTraceability(project.id, filters);
  const [openReq, setOpenReq] = useState<string | null>(null);
  const [openImpact, setOpenImpact] = useState<string | null>(null);
  const s = trace.data?.summary;
  const stat = (label: string, value: number | string) => (
    <Card><CardContent className="p-4"><p className="text-xs text-muted-foreground">{label}</p><p className="text-xl font-semibold tabular-nums">{value}</p></CardContent></Card>
  );
  return (
    <>
      {s && (
        <div className="mb-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
          {stat("Requirements", s.requirements)}
          {stat("Approved", s.approved)}
          {stat("Covered by approved tests", s.approved ? `${s.covered} (${Math.round((100 * s.covered) / s.approved)}%)` : "—")}
          {stat("Automated", s.automated)}
          {stat("With outdated tests", s.with_outdated_tests)}
        </div>
      )}
      <div className="mb-4 flex flex-col gap-2 sm:flex-row">
        <Select aria-label="Filter by module" className="sm:w-44" value={filters.module_id} onChange={(e) => setFilters({ ...filters, module_id: e.target.value })}>
          <option value="">All modules</option>
          {modules.data?.map((m) => <option key={m.id} value={m.id}>{m.name}</option>)}
        </Select>
        <Select aria-label="Filter by status" className="sm:w-40" value={filters.status} onChange={(e) => setFilters({ ...filters, status: e.target.value })}>
          <option value="">All statuses</option>
          {Object.entries(REQUIREMENT_STATUS_LABELS).map(([v, l]) => <option key={v} value={v}>{l}</option>)}
        </Select>
        <label className="flex items-center gap-2 text-sm">
          <input type="checkbox" checked={!!filters.uncovered} onChange={(e) => setFilters({ ...filters, uncovered: e.target.checked ? "true" : "" })} />
          Only requirements without an approved test
        </label>
      </div>
      {trace.isPending ? (
        <LoadingRows />
      ) : trace.isError ? (
        <ErrorState error={trace.error} onRetry={() => trace.refetch()} />
      ) : trace.data.rows.length === 0 ? (
        <EmptyState icon={Network} title="Nothing to trace yet" description="Requirements appear here with their designs, gaps, test cases, bugs and scripts." />
      ) : (
        <Table>
          <THead>
            <TR>
              <TH className="w-24">Key</TH>
              <TH>Requirement</TH>
              <TH className="hidden md:table-cell">Designs</TH>
              <TH className="hidden md:table-cell">Gaps</TH>
              <TH>Test cases</TH>
              <TH className="hidden lg:table-cell">Bugs</TH>
              <TH className="hidden lg:table-cell">Automation</TH>
            </TR>
          </THead>
          <TBody>
            {trace.data.rows.map((r) => (
              <TR key={r.id}>
                <TD className="font-mono text-xs">{r.key}</TD>
                <TD className="max-w-sm">
                  <button className="text-left font-medium hover:underline" onClick={() => setOpenReq(r.id)}>{r.title}</button>
                  <span className="flex items-center gap-2 text-xs text-muted-foreground">
                    <RequirementStatusBadge status={r.status} /> v{r.version}
                  </span>
                </TD>
                <TD className="hidden tabular-nums md:table-cell">{r.designs.length}</TD>
                <TD className="hidden tabular-nums md:table-cell">{r.gaps.length}</TD>
                <TD>
                  <span className="tabular-nums">{r.approved_test_cases}/{r.test_cases.length} approved</span>
                  {r.outdated_test_cases > 0 && (
                    <Badge variant="warning" className="ml-2" title="Written for an older version of the requirement">{r.outdated_test_cases} outdated</Badge>
                  )}
                  {r.status === "approved" && r.approved_test_cases === 0 && <Badge variant="outline" className="ml-2">Not covered</Badge>}
                </TD>
                <TD className="hidden tabular-nums lg:table-cell">{r.bugs.length}</TD>
                <TD className="hidden text-xs lg:table-cell">
                  {r.scripts.length ? r.scripts.map((sc) => `${sc.key}${sc.last_run ? ` ${sc.last_run.status}` : ""}`).join(", ") : "—"}
                </TD>
              </TR>
            ))}
          </TBody>
        </Table>
      )}
      <TraceDialog projectId={project.id} reqId={openReq} canEdit={canEdit} onClose={() => setOpenReq(null)} onImpact={(id) => {
        setOpenReq(null);
        setOpenImpact(id);
      }} />
      <ImpactDialog projectId={project.id} analysisId={openImpact} canEdit={canEdit} onClose={() => setOpenImpact(null)} />
    </>
  );
}
