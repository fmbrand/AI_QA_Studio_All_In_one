"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, Pencil, Trash2, XCircle } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";

import { EvidenceList } from "@/components/qa/evidence-list";
import { TestCaseForm } from "@/components/qa/test-case-form";
import { OriginBadge, PriorityBadge, RequirementStatusBadge } from "@/components/shared/badges";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { ErrorState, LoadingRows } from "@/components/ui/states";
import { api, errorMessage } from "@/lib/api";
import { keys, useTestCase } from "@/lib/queries";
import type { Module, Requirement } from "@/lib/types";
import { formatDateTime, TEST_TYPE_LABELS } from "@/lib/utils";
import { CommentsPanel } from "@/components/collab/comments-panel";

interface Props {
  projectId: string;
  caseId: string | null;
  modules: Module[];
  requirements: Requirement[];
  canEdit: boolean;
  onClose: () => void;
}

export function TestCaseDialog({ projectId, caseId, modules, requirements, canEdit, onClose }: Props) {
  const queryClient = useQueryClient();
  const tc = useTestCase(projectId, caseId);
  const [editing, setEditing] = useState(false);
  const refresh = () => {
    queryClient.invalidateQueries({ queryKey: ["project", projectId, "test-cases"] });
    queryClient.invalidateQueries({ queryKey: ["project", projectId, "test-case", caseId] });
    queryClient.invalidateQueries({ queryKey: keys.dashboard });
  };
  const review = useMutation({
    mutationFn: ({ action, version }: { action: "approve" | "reject"; version: number }) =>
      api.post(`/projects/${projectId}/test-cases/${caseId}/${action}`, action === "reject" ? {} : undefined, {
        "If-Match": `"${version}"`,
      }),
    onSuccess: (_, { action }) => {
      refresh();
      toast.success(action === "approve" ? "Approved" : "Rejected");
    },
    onError: (err) => toast.error(errorMessage(err)),
  });
  const remove = useMutation({
    mutationFn: () => api.delete(`/projects/${projectId}/test-cases/${caseId}`),
    onSuccess: () => {
      refresh();
      onClose();
    },
    onError: (err) => toast.error(errorMessage(err)),
  });
  const close = () => {
    setEditing(false);
    onClose();
  };
  const d = tc.data;
  const c = d?.current;

  return (
    <Dialog open={!!caseId} onOpenChange={(open) => !open && close()}>
      <DialogContent wide>
        <DialogHeader>
          <DialogTitle className="flex flex-wrap items-center gap-2">
            <span className="font-mono text-sm">{d?.key}</span> {c?.title}
          </DialogTitle>
          {d && c && (
            <DialogDescription className="flex flex-wrap items-center gap-2">
              <RequirementStatusBadge status={d.status} /> <PriorityBadge priority={c.priority} />
              <OriginBadge origin={c.origin} confidence={c.confidence} />
              <span>
                v{d.current_version_no}
                {d.approved_version_no && d.approved_version_no !== d.current_version_no && ` · v${d.approved_version_no} approved`}
              </span>
            </DialogDescription>
          )}
        </DialogHeader>
        {tc.isPending ? (
          <LoadingRows />
        ) : tc.isError ? (
          <ErrorState error={tc.error} onRetry={() => tc.refetch()} />
        ) : (
          d &&
          c &&
          (editing ? (
            <TestCaseForm
              initial={c}
              modules={modules}
              requirements={requirements}
              submitLabel="Save as new version"
              onCancel={() => setEditing(false)}
              onSubmit={async (input) => {
                await api.patch(`/projects/${projectId}/test-cases/${d.id}`, input, d.current_version_no);
                refresh();
                setEditing(false);
                toast.success("Saved as a new version; review it again");
              }}
            />
          ) : (
            <div className="grid gap-4 text-sm">
              {canEdit && (
                <div className="flex flex-wrap gap-2">
                  {d.status !== "approved" && (
                    <Button size="sm" loading={review.isPending} onClick={() => review.mutate({ action: "approve", version: d.current_version_no })}>
                      <CheckCircle2 />
                      Approve
                    </Button>
                  )}
                  {d.status !== "rejected" && (
                    <Button size="sm" variant="outline" onClick={() => review.mutate({ action: "reject", version: d.current_version_no })}>
                      <XCircle />
                      Reject
                    </Button>
                  )}
                  <Button size="sm" variant="outline" onClick={() => setEditing(true)}>
                    <Pencil />
                    Edit
                  </Button>
                  <Button size="sm" variant="ghost" loading={remove.isPending} onClick={() => confirm(`Delete ${d.key}?`) && remove.mutate()}>
                    <Trash2 />
                    Delete
                  </Button>
                </div>
              )}
              <dl className="grid gap-2 sm:grid-cols-[10rem_1fr]">
                <dt className="text-muted-foreground">Expected result</dt>
                <dd>{c.expected_result}</dd>
                <dt className="text-muted-foreground">Module</dt>
                <dd>{modules.find((m) => m.id === c.module_id)?.name ?? "—"}</dd>
                <dt className="text-muted-foreground">Type · role</dt>
                <dd>
                  {TEST_TYPE_LABELS[c.test_type]} · {c.user_role ?? "any role"}
                </dd>
                {c.preconditions && (
                  <>
                    <dt className="text-muted-foreground">Preconditions</dt>
                    <dd>{c.preconditions}</dd>
                  </>
                )}
                {c.steps.length > 0 && (
                  <>
                    <dt className="text-muted-foreground">Steps</dt>
                    <dd>
                      <ol className="list-decimal pl-5">
                        {c.steps.map((s, i) => (
                          <li key={i}>{s}</li>
                        ))}
                      </ol>
                    </dd>
                  </>
                )}
              </dl>
              <section className="grid gap-2">
                <h3 className="font-medium">Sources</h3>
                <EvidenceList refs={c.source_refs} empty="Written by hand; no sources." />
              </section>
              {d.versions.length > 1 && (
                <details>
                  <summary className="cursor-pointer font-medium">History ({d.versions.length} versions)</summary>
                  <ul className="mt-2 grid gap-2">
                    {d.versions.map((v) => (
                      <li key={v.id} className="rounded-md border px-3 py-2">
                        <p className="text-xs text-muted-foreground">
                          v{v.version} · {v.origin} · {formatDateTime(v.created_at)}
                          {v.change_reason && ` · ${v.change_reason}`}
                        </p>
                        <p>{v.title}</p>
                        <p className="text-muted-foreground">{v.expected_result}</p>
                      </li>
                    ))}
                  </ul>
                </details>
              )}
            </div>
          ))
        )}
        {caseId && <CommentsPanel projectId={projectId} entityType="test_case" entityId={caseId} canAssign={canEdit} />}
      </DialogContent>
    </Dialog>
  );
}
