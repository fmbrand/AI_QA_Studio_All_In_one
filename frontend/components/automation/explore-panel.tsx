"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Check, Compass, Square, X } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";

import { Badge, type BadgeProps } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Field, Input, Select, Textarea } from "@/components/ui/form";
import { EmptyState, ErrorState, LoadingRows } from "@/components/ui/states";
import { api, errorMessage } from "@/lib/api";
import { useAIStatus, useEnvironments, useExploreSession, useExploreSessions } from "@/lib/queries";
import type { ExploreAction, ExploreSession } from "@/lib/types";
import { timeAgo } from "@/lib/utils";

const SESSION_VARIANT: Record<ExploreSession["status"], BadgeProps["variant"]> = {
  queued: "outline",
  running: "primary",
  awaiting_approval: "warning",
  completed: "success",
  failed: "destructive",
  cancelled: "default",
};
const ACTION_VARIANT: Record<ExploreAction["status"], BadgeProps["variant"]> = {
  executed: "success",
  failed: "destructive",
  pending: "warning",
  approved: "primary",
  rejected: "default",
  blocked: "destructive",
  expired: "default",
};

function SessionDialog({ projectId, sessionId, canEdit, onClose }: { projectId: string; sessionId: string | null; canEdit: boolean; onClose: () => void }) {
  const queryClient = useQueryClient();
  const sess = useExploreSession(projectId, sessionId);
  const base = `/projects/${projectId}/automation/explore/${sessionId}`;
  const refresh = () => {
    queryClient.invalidateQueries({ queryKey: ["project", projectId, "explore"] });
    queryClient.invalidateQueries({ queryKey: ["project", projectId, "explore-session", sessionId] });
  };
  const decide = useMutation({
    mutationFn: ({ id, approve }: { id: string; approve: boolean }) => api.post(`${base}/actions/${id}/${approve ? "approve" : "reject"}`),
    onSuccess: refresh,
    onError: (err) => toast.error(errorMessage(err)),
  });
  const stop = useMutation({
    mutationFn: () => api.post(`${base}/stop`),
    onSuccess: refresh,
    onError: (err) => toast.error(errorMessage(err)),
  });
  const s = sess.data;
  const live = s && ["queued", "running", "awaiting_approval"].includes(s.status);
  return (
    <Dialog open={!!sessionId} onOpenChange={(open) => !open && onClose()}>
      <DialogContent wide className="max-w-5xl">
        <DialogHeader>
          <DialogTitle className="flex flex-wrap items-center gap-2">
            Explore {s?.start_url} {s && <Badge variant={SESSION_VARIANT[s.status]}>{s.status.replace("_", " ")}</Badge>}
          </DialogTitle>
          <DialogDescription>{s?.goal}</DialogDescription>
        </DialogHeader>
        {sess.isPending ? (
          <LoadingRows />
        ) : sess.isError ? (
          <ErrorState error={sess.error} onRetry={() => sess.refetch()} />
        ) : (
          s && (
            <div className="grid gap-4 text-sm lg:grid-cols-[minmax(0,3fr)_minmax(0,2fr)]">
              <section className="grid content-start gap-2">
                <div className="flex items-center justify-between">
                  <h3 className="font-medium">Tool calls ({s.actions?.length ?? 0})</h3>
                  {canEdit && live && (
                    <Button size="sm" variant="ghost" loading={stop.isPending} onClick={() => stop.mutate()}>
                      <Square />
                      Stop
                    </Button>
                  )}
                </div>
                {s.status === "queued" && <p className="text-muted-foreground">Waiting for the worker to start the sandboxed browser…</p>}
                {s.error && <p className="rounded-md border border-destructive/50 px-3 py-2 text-destructive">{s.error}</p>}
                <ol className="grid gap-2" aria-label="Tool calls">
                  {s.actions?.map((a) => (
                    <li key={a.id} className={a.status === "pending" ? "rounded-md border-2 border-warning p-3" : "rounded-md border p-3"}>
                      <p className="flex flex-wrap items-center gap-2">
                        <span className="text-xs text-muted-foreground">#{a.seq}</span>
                        <code className="font-medium">{a.tool}</code>
                        <Badge variant={ACTION_VARIANT[a.status]}>{a.status}</Badge>
                        {a.needs_approval && a.status !== "pending" && <span className="text-xs text-muted-foreground">needed approval</span>}
                      </p>
                      {a.reason && <p className="text-muted-foreground">{a.reason}</p>}
                      {Object.keys(a.arguments).length > 0 && (
                        <pre className="mt-1 overflow-x-auto rounded bg-muted/50 p-2 text-xs">{JSON.stringify(a.arguments, null, 1)}</pre>
                      )}
                      {a.status === "pending" && canEdit && (
                        <div className="mt-2 flex gap-2">
                          <Button size="sm" loading={decide.isPending && decide.variables?.approve} onClick={() => decide.mutate({ id: a.id, approve: true })}>
                            <Check />
                            Approve
                          </Button>
                          <Button size="sm" variant="outline" onClick={() => decide.mutate({ id: a.id, approve: false })}>
                            <X />
                            Refuse
                          </Button>
                        </div>
                      )}
                      {a.result && (
                        <details className="mt-1">
                          <summary className="cursor-pointer text-xs text-muted-foreground">Result</summary>
                          <pre className="mt-1 max-h-48 overflow-auto whitespace-pre-wrap text-xs">{a.result}</pre>
                        </details>
                      )}
                    </li>
                  ))}
                </ol>
              </section>
              <section className="grid content-start gap-2">
                <h3 className="font-medium">What it learned</h3>
                {s.summary ? <p>{s.summary}</p> : <p className="text-muted-foreground">Nothing yet.</p>}
                {s.findings.length > 0 && (
                  <ul className="grid gap-2" aria-label="Locators found">
                    {s.findings.map((f) => (
                      <li key={f.locator} className="rounded-md border p-2">
                        <p className="font-medium">{f.element} <span className="text-xs font-normal text-muted-foreground">{f.page}</span></p>
                        <code className="break-all text-xs">{f.locator}</code>
                        {f.note && <p className="text-xs text-muted-foreground">{f.note}</p>}
                      </li>
                    ))}
                  </ul>
                )}
                <p className="text-xs text-muted-foreground">Locators from completed sessions are given to script generation.</p>
              </section>
            </div>
          )
        )}
      </DialogContent>
    </Dialog>
  );
}

export function ExplorePanel({ projectId, canEdit }: { projectId: string; canEdit: boolean }) {
  const queryClient = useQueryClient();
  const sessions = useExploreSessions(projectId);
  const envs = useEnvironments(projectId);
  const ai = useAIStatus();
  const [envId, setEnvId] = useState("");
  const [path, setPath] = useState("/");
  const [goal, setGoal] = useState("");
  const [openId, setOpenId] = useState<string | null>(null);
  const authorized = (envs.data ?? []).filter((e) => e.authorized);
  const ready = (ai.data?.llm.configured ?? false) && (ai.data?.sandbox.configured ?? false);
  const start = useMutation({
    mutationFn: () => api.post<ExploreSession>(`/projects/${projectId}/automation/explore`, {
      environment_id: envId || authorized[0]?.id, start_path: path.trim() || "/", goal: goal.trim(),
    }),
    onSuccess: (s) => {
      setGoal("");
      queryClient.invalidateQueries({ queryKey: ["project", projectId, "explore"] });
      setOpenId(s.id);
    },
    onError: (err) => toast.error(errorMessage(err)),
  });
  const rows = sessions.data ?? [];
  return (
    <div className="grid gap-4 lg:grid-cols-[22rem_minmax(0,1fr)]">
      {canEdit && (
        <Card className="self-start">
          <CardHeader>
            <CardTitle className="text-base">Explore with AI</CardTitle>
            <CardDescription>
              The AI drives a sandboxed browser through Playwright MCP to learn pages and stable locators. It can only open the
              environment&apos;s hosts, every tool call is logged, and clicks, typing and form submits wait for your approval.
            </CardDescription>
          </CardHeader>
          <CardContent>
            {!ready ? (
              <p className="text-sm text-muted-foreground">
                Needs a language model (Settings › AI model) and the sandbox (SANDBOX_ENGINE) on the server.
              </p>
            ) : authorized.length === 0 ? (
              <p className="text-sm text-muted-foreground">No authorized environment. A project admin must authorize one.</p>
            ) : (
              <form className="grid gap-3" onSubmit={(e) => {
                e.preventDefault();
                start.mutate();
              }}>
                <Field label="Environment" htmlFor="ex-env">
                  <Select id="ex-env" value={envId || authorized[0].id} onChange={(e) => setEnvId(e.target.value)}>
                    {authorized.map((e) => <option key={e.id} value={e.id}>{e.name}</option>)}
                  </Select>
                </Field>
                <Field label="Start path" htmlFor="ex-path">
                  <Input id="ex-path" value={path} onChange={(e) => setPath(e.target.value)} />
                </Field>
                <Field label="Goal" htmlFor="ex-goal" required hint="For example: learn the sign-in form and the dashboard after signing in.">
                  <Textarea id="ex-goal" required minLength={5} maxLength={1000} rows={3} value={goal} onChange={(e) => setGoal(e.target.value)} />
                </Field>
                <Button type="submit" loading={start.isPending}>
                  <Compass />
                  Start exploring
                </Button>
              </form>
            )}
          </CardContent>
        </Card>
      )}
      <section className={canEdit ? undefined : "lg:col-span-2"}>
        {sessions.isPending ? (
          <LoadingRows />
        ) : sessions.isError ? (
          <ErrorState error={sessions.error} onRetry={() => sessions.refetch()} />
        ) : rows.length === 0 ? (
          <EmptyState icon={Compass} title="No explore sessions" description="Sessions and their full tool log are kept here." />
        ) : (
          <ul className="grid gap-2">
            {rows.map((s) => (
              <li key={s.id}>
                <button className="w-full rounded-md border p-3 text-left text-sm hover:bg-accent" onClick={() => setOpenId(s.id)}>
                  <span className="flex flex-wrap items-center justify-between gap-2">
                    <span className="font-medium">{s.goal}</span>
                    <Badge variant={SESSION_VARIANT[s.status]}>{s.status.replace("_", " ")}</Badge>
                  </span>
                  <span className="block text-xs text-muted-foreground">
                    {s.environment_name} · {s.start_url} · {s.steps} step(s) · {s.findings.length} locator(s) · {timeAgo(s.created_at)}
                  </span>
                </button>
              </li>
            ))}
          </ul>
        )}
      </section>
      <SessionDialog projectId={projectId} sessionId={openId} canEdit={canEdit} onClose={() => setOpenId(null)} />
    </div>
  );
}
