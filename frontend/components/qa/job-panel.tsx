"use client";

import { useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, Loader2, Sparkles, X } from "lucide-react";
import { useEffect } from "react";

import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { keys, useJob } from "@/lib/queries";

interface Props {
  projectId: string;
  jobId: string;
  running: string;
  /** Query key prefixes under the project to refresh when the job finishes. */
  refresh: string[];
  done: (result: Record<string, unknown>) => React.ReactNode;
  onDismiss: () => void;
}

/** Live progress of a background AI job, then its outcome. */
export function JobPanel({ projectId, jobId, running, refresh, done, onDismiss }: Props) {
  const queryClient = useQueryClient();
  const job = useJob(jobId);
  const status = job.data?.status;
  useEffect(() => {
    if (status === "succeeded" || status === "failed") {
      for (const k of refresh) queryClient.invalidateQueries({ queryKey: ["project", projectId, k] });
      queryClient.invalidateQueries({ queryKey: keys.dashboard });
    }
  }, [status, projectId, queryClient, refresh]);
  if (!job.data) return null;
  const j = job.data;
  const active = j.status === "queued" || j.status === "running";
  return (
    <Card className="mb-4" role="status" aria-live="polite">
      <CardContent className="grid gap-2 p-4 text-sm">
        <div className="flex items-start justify-between gap-2">
          <div className="flex items-start gap-2 font-medium">
            {active ? (
              <Loader2 className="mt-0.5 size-4 shrink-0 animate-spin" />
            ) : j.status === "succeeded" ? (
              <Sparkles className="mt-0.5 size-4 shrink-0 text-primary" />
            ) : (
              <AlertTriangle className="mt-0.5 size-4 shrink-0 text-destructive" />
            )}
            <div>
              {active ? `${running} ${j.stage ?? ""} (${j.progress}%)` : j.status === "succeeded" && j.result ? done(j.result) : `Job ${j.status}`}
            </div>
          </div>
          {!active && (
            <Button variant="ghost" size="icon" aria-label="Dismiss" onClick={onDismiss}>
              <X />
            </Button>
          )}
        </div>
        {j.status === "queued" && j.attempts === 0 && (
          <p className="text-xs text-muted-foreground">Waiting for the worker. Make sure it is running.</p>
        )}
        {j.error && <p className="text-destructive">{j.error}</p>}
      </CardContent>
    </Card>
  );
}

