"use client";

import { useState } from "react";

import { BarChart, LineChart } from "@/components/charts";
import { useCurrentProject } from "@/components/project/project-context";
import { Card, CardContent } from "@/components/ui/card";
import { Input, Select } from "@/components/ui/form";
import { ErrorState, LoadingRows } from "@/components/ui/states";
import { useAnalytics, useModules } from "@/lib/queries";
import { GAP_STATUS_LABELS, PRIORITY_LABELS, SEVERITY_LABELS } from "@/lib/utils";

const pct = (v: number) => `${Math.round(v)}%`;
const short = (iso: string) => iso.slice(5);

export default function ReportsPage() {
  const { project } = useCurrentProject();
  const modules = useModules(project.id);
  const [f, setF] = useState({ module_id: "", from: "", to: "", status: "" });
  const data = useAnalytics(project.id, f);
  const a = data.data;
  const tile = (label: string, value: string | number, hint?: string) => (
    <Card>
      <CardContent className="p-4">
        <p className="text-xs text-muted-foreground">{label}</p>
        <p className="text-2xl font-semibold tabular-nums">{value}</p>
        {hint && <p className="text-xs text-muted-foreground">{hint}</p>}
      </CardContent>
    </Card>
  );
  return (
    <div className="grid gap-4">
      <div className="flex flex-col gap-2 sm:flex-row sm:flex-wrap sm:items-center">
        <Select aria-label="Module" className="sm:w-44" value={f.module_id} onChange={(e) => setF({ ...f, module_id: e.target.value })}>
          <option value="">All modules</option>
          {modules.data?.map((m) => <option key={m.id} value={m.id}>{m.name}</option>)}
        </Select>
        <label className="flex items-center gap-2 text-sm">
          From <Input type="date" aria-label="From" className="w-40" value={f.from} onChange={(e) => setF({ ...f, from: e.target.value })} />
        </label>
        <label className="flex items-center gap-2 text-sm">
          To <Input type="date" aria-label="To" className="w-40" value={f.to} onChange={(e) => setF({ ...f, to: e.target.value })} />
        </label>
        <Select aria-label="Status" className="sm:w-44" value={f.status} onChange={(e) => setF({ ...f, status: e.target.value })}>
          <option value="">Any status</option>
          <option value="approved">Approved</option>
          <option value="draft">Draft</option>
          <option value="rejected">Rejected</option>
          {Object.entries(GAP_STATUS_LABELS).map(([v, l]) => <option key={v} value={v}>{l} (gaps)</option>)}
        </Select>
        {a && <span className="text-xs text-muted-foreground">{a.range.from} – {a.range.to}</span>}
      </div>
      {data.isPending ? (
        <LoadingRows />
      ) : data.isError ? (
        <ErrorState error={data.error} onRetry={() => data.refetch()} />
      ) : (
        a && (
          <>
            <section aria-label="Totals" className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
              {tile("Requirements", a.totals.requirements, `${a.totals.approved_requirements} approved`)}
              {tile("Test coverage", a.totals.coverage_pct === null ? "—" : `${a.totals.coverage_pct}%`,
                `${a.totals.covered_requirements} of ${a.totals.approved_requirements} approved requirements have an approved test`)}
              {tile("Test cases", a.totals.test_cases, `${a.totals.approved_test_cases} approved`)}
              {tile("Gaps", a.totals.gaps, `${a.totals.open_gaps} open or under review`)}
              {tile("Bug reports", a.totals.bug_reports)}
              {tile("Automation runs", a.totals.automation_runs)}
              {tile("Run pass rate", a.totals.pass_rate_pct === null ? "—" : `${a.totals.pass_rate_pct}%`, "Passed runs of finished runs")}
            </section>
            <div className="grid gap-4 lg:grid-cols-2">
              <Card><CardContent className="p-4">
                <BarChart title="Test executions per day" stacked
                  rows={a.execution_trend.map((d) => ({ label: short(d.date), passed: d.passed, failed: d.failed, error: d.error }))}
                  series={[{ key: "passed", label: "Passed", color: "var(--viz-good)" }, { key: "failed", label: "Failed", color: "var(--viz-critical)" },
                    { key: "error", label: "Errored", color: "var(--viz-warning)" }]} />
              </CardContent></Card>
              <Card><CardContent className="p-4">
                <LineChart title="Automation success rate per day" max={100} format={pct}
                  rows={a.execution_trend.map((d) => {
                    const n = d.passed + d.failed + d.error;
                    return { label: short(d.date), rate: n ? (100 * d.passed) / n : null };
                  })}
                  series={{ key: "rate", label: "Passed", color: "var(--viz-1)" }} />
              </CardContent></Card>
              <Card><CardContent className="p-4">
                <BarChart title="Bug reports by severity" showValues
                  rows={a.bug_severity.map((b) => ({ label: b.severity === "unset" ? "Not set" : SEVERITY_LABELS[b.severity as keyof typeof SEVERITY_LABELS], count: b.count }))}
                  series={[{ key: "count", label: "Bug reports", color: "var(--viz-1)" }]} />
              </CardContent></Card>
              <Card><CardContent className="p-4">
                <BarChart title="Gaps by priority"
                  rows={a.gap_priority.map((g) => ({ label: PRIORITY_LABELS[g.priority], total: g.total, open: g.open }))}
                  series={[{ key: "total", label: "All gaps", color: "var(--viz-1)" }, { key: "open", label: "Open or under review", color: "var(--viz-2)" }]} />
              </CardContent></Card>
              <Card className="lg:col-span-2"><CardContent className="p-4">
                {a.module_coverage.length ? (
                  <BarChart title="Test coverage by module (approved requirements with an approved test)" max={100} format={pct} showValues
                    rows={a.module_coverage.map((m) => ({ label: m.module, coverage: m.approved_requirements ? (100 * m.covered_requirements) / m.approved_requirements : 0 }))}
                    series={[{ key: "coverage", label: "Coverage", color: "var(--viz-1)" }]} />
                ) : (
                  <p className="text-sm text-muted-foreground">Add modules to see coverage by module.</p>
                )}
              </CardContent></Card>
            </div>
          </>
        )
      )}
    </div>
  );
}
