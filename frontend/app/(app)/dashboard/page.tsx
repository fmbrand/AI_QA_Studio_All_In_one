"use client";

import { Bot, Bug, ClipboardCheck, ClipboardList, FileText, FolderKanban, ListChecks, Plus } from "lucide-react";
import Link from "next/link";

import { PageHeader } from "@/components/layout/app-shell";
import { ENTITY_TAB } from "@/components/collab/inbox";
import { useAuth } from "@/components/providers/auth-provider";
import { ActivityList } from "@/components/shared/activity-list";
import { JobStatusBadge } from "@/components/shared/badges";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { EmptyState, ErrorState, Skeleton } from "@/components/ui/states";
import { useDashboard, useMe, useMyAssignments } from "@/lib/queries";
import { timeAgo } from "@/lib/utils";

function Stat({ label, value, hint, icon: Icon }: { label: string; value: number; hint?: string; icon: typeof FolderKanban }) {
  return (
    <Card>
      <CardContent className="flex items-center justify-between p-5">
        <div>
          <p className="text-sm text-muted-foreground">{label}</p>
          <p className="mt-1 text-2xl font-semibold tabular-nums">{value}</p>
          {hint && <p className="text-xs text-muted-foreground">{hint}</p>}
        </div>
        <Icon className="size-5 text-muted-foreground" />
      </CardContent>
    </Card>
  );
}

const JOB_LABELS: Record<string, string> = {
  document_ingest: "Document indexing",
  requirement_extraction: "Requirement extraction (AI)",
};

export default function DashboardPage() {
  const { user } = useAuth();
  const dashboard = useDashboard();
  const me = useMe();
  const projectName = (id: string) => me.data?.memberships.find((m) => m.project_id === id)?.project_name ?? "Project";
  const assigned = useMyAssignments();

  return (
    <>
      <PageHeader
        title={`Welcome, ${user?.name.split(" ")[0] ?? ""}`}
        description="Your QA workspace across all projects."
        actions={
          <Button asChild>
            <Link href="/projects?new=1">
              <Plus />
              New project
            </Link>
          </Button>
        }
      />
      {dashboard.isError ? (
        <ErrorState error={dashboard.error} onRetry={() => dashboard.refetch()} />
      ) : (
        <div className="grid gap-6">
          <section aria-label="Totals" className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
            {dashboard.isPending ? (
              Array.from({ length: 6 }, (_, i) => <Skeleton key={i} className="h-24" />)
            ) : (
              (() => {
                const t = dashboard.data.totals;
                const finished = t.passed_runs + t.failed_runs;
                return (
                  <>
                    <Stat label="Projects" value={t.projects} hint={`${t.active_projects} active · ${t.archived_projects} archived`} icon={FolderKanban} />
                    <Stat label="Documents" value={t.documents} hint={`${t.modules} module(s)`} icon={FileText} />
                    <Stat label="Requirements" value={t.requirements} hint={`${t.approved_requirements} approved`} icon={ClipboardList} />
                    <Stat label="Test cases" value={t.test_cases} hint={`${t.approved_test_cases} approved`} icon={ListChecks} />
                    <Stat label="Gaps" value={t.gaps} hint={`${t.open_gaps} open or under review`} icon={ClipboardCheck} />
                    <Stat label="Bug reports" value={t.bug_reports} icon={Bug} />
                    <Stat label="Automation runs" value={t.automation_runs}
                      hint={finished ? `${Math.round((100 * t.passed_runs) / finished)}% passed · ${t.failed_runs} failed or errored` : "None finished yet"}
                      icon={Bot} />
                  </>
                );
              })()
            )}
          </section>

          <div className="grid gap-6 lg:grid-cols-5">
            <Card className="lg:col-span-3">
              <CardHeader>
                <CardTitle>Recent activity</CardTitle>
                <CardDescription>Changes across your projects</CardDescription>
              </CardHeader>
              <CardContent>
                {dashboard.isPending ? (
                  <Skeleton className="h-40" />
                ) : dashboard.data.recent_activity.length === 0 ? (
                  <EmptyState
                    title="No activity yet"
                    description="Create a project and upload its requirements to get started."
                  />
                ) : (
                  <ActivityList items={dashboard.data.recent_activity} showProject={projectName} />
                )}
              </CardContent>
            </Card>
            <Card className="lg:col-span-2">
              <CardHeader>
                <CardTitle>Recent background jobs</CardTitle>
                <CardDescription>Document processing and, later, AI operations</CardDescription>
              </CardHeader>
              <CardContent>
                {dashboard.isPending ? (
                  <Skeleton className="h-40" />
                ) : dashboard.data.recent_jobs.length === 0 ? (
                  <p className="text-sm text-muted-foreground">No jobs have run yet.</p>
                ) : (
                  <ul className="grid gap-2 text-sm">
                    {dashboard.data.recent_jobs.map((j) => (
                      <li key={j.id} className="flex items-center justify-between gap-2">
                        <span className="min-w-0">
                          <span className="block truncate">{JOB_LABELS[j.kind] ?? j.kind}</span>
                          <span className="block text-xs text-muted-foreground">
                            {j.project_id ? projectName(j.project_id) : ""} · {timeAgo(j.created_at)}
                          </span>
                        </span>
                        <JobStatusBadge status={j.status} />
                      </li>
                    ))}
                  </ul>
                )}
              </CardContent>
            </Card>
          </div>

          <Card>
            <CardHeader>
              <CardTitle>Assigned to me</CardTitle>
              <CardDescription>Artifacts a teammate asked you to review</CardDescription>
            </CardHeader>
            <CardContent>
              {!assigned.data?.length ? (
                <p className="text-sm text-muted-foreground">Nothing to review.</p>
              ) : (
                <ul className="grid gap-2 text-sm sm:grid-cols-2 lg:grid-cols-3">
                  {assigned.data.map((a) => (
                    <li key={a.entity_id}>
                      <Link href={`/projects/${a.project_id}/${ENTITY_TAB[a.entity_type]}`} className="flex items-center gap-2 rounded-md border px-3 py-2 hover:bg-accent">
                        <span className="flex-1 font-mono text-xs">{a.label}</span>
                        <span className="text-xs text-muted-foreground">{a.entity_type.replace("_", " ")} · {timeAgo(a.assigned_at)}</span>
                      </Link>
                    </li>
                  ))}
                </ul>
              )}
            </CardContent>
          </Card>
        </div>
      )}
    </>
  );
}
