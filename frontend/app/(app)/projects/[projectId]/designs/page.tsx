"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Frame, Link2, Sparkles, Upload } from "lucide-react";
import { useRef, useState } from "react";
import { toast } from "sonner";

import { useCurrentProject } from "@/components/project/project-context";
import { JobPanel } from "@/components/qa/job-panel";
import { ScreenDialog } from "@/components/qa/screen-dialog";
import { ScreenStatusBadge } from "@/components/shared/badges";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input, Select } from "@/components/ui/form";
import { EmptyState, ErrorState, LoadingRows } from "@/components/ui/states";
import { Table, TBody, TD, TH, THead, TR } from "@/components/ui/table";
import { api, errorMessage } from "@/lib/api";
import { keys, useAIStatus, useFigma, useJobs, useModules, useScreens } from "@/lib/queries";
import type { DesignScreen, FigmaFile, Job } from "@/lib/types";
import { timeAgo } from "@/lib/utils";

const IMAGE_TYPES = ".png,.jpg,.jpeg,.webp";

function FigmaFileCard({ projectId, file, moduleId, canEdit, onStarted }: {
  projectId: string;
  file: FigmaFile;
  moduleId: string;
  canEdit: boolean;
  onStarted: (job: Job) => void;
}) {
  const [picked, setPicked] = useState<Set<string>>(new Set());
  const start = useMutation({
    mutationFn: () =>
      api.post<Job>(`/projects/${projectId}/figma/files/${file.id}/import`, {
        node_ids: [...picked],
        module_id: moduleId || null,
      }),
    onSuccess: (job) => {
      setPicked(new Set());
      onStarted(job);
      toast.success("Import started");
    },
    onError: (err) => toast.error(errorMessage(err)),
  });
  return (
    <details className="rounded-md border px-3 py-2 text-sm">
      <summary className="cursor-pointer font-medium">
        {file.name} <span className="font-normal text-muted-foreground">· {file.frames.length} frame(s)</span>
      </summary>
      <ul className="mt-2 grid max-h-64 gap-1 overflow-y-auto">
        {file.frames.map((f) => (
          <li key={f.node_id}>
            <label className="flex items-center gap-2">
              <input
                type="checkbox"
                disabled={!canEdit}
                checked={picked.has(f.node_id)}
                onChange={(e) =>
                  setPicked((s) => {
                    const next = new Set(s);
                    if (e.target.checked) next.add(f.node_id);
                    else next.delete(f.node_id);
                    return next;
                  })
                }
              />
              {f.name} <span className="text-xs text-muted-foreground">{f.page}</span>
            </label>
          </li>
        ))}
      </ul>
      {canEdit && (
        <Button size="sm" className="mt-2" disabled={picked.size === 0 || picked.size > 50} loading={start.isPending} onClick={() => start.mutate()}>
          Import {picked.size || ""} frame{picked.size === 1 ? "" : "s"}
        </Button>
      )}
    </details>
  );
}

function FigmaCard({ projectId, moduleId, canEdit, canAdmin, onStarted }: {
  projectId: string;
  moduleId: string;
  canEdit: boolean;
  canAdmin: boolean;
  onStarted: (job: Job) => void;
}) {
  const queryClient = useQueryClient();
  const figma = useFigma(projectId);
  const [token, setToken] = useState("");
  const [url, setUrl] = useState("");
  const refresh = () => queryClient.invalidateQueries({ queryKey: ["project", projectId, "figma"] });
  const connect = useMutation({
    mutationFn: () => api.post(`/projects/${projectId}/figma/connect`, { token: token.trim() }),
    onSuccess: () => {
      setToken("");
      refresh();
      toast.success("Figma connected");
    },
    onError: (err) => toast.error(errorMessage(err)),
  });
  const disconnect = useMutation({
    mutationFn: () => api.delete(`/projects/${projectId}/figma/connect`),
    onSuccess: refresh,
    onError: (err) => toast.error(errorMessage(err)),
  });
  const addFile = useMutation({
    mutationFn: () => api.post(`/projects/${projectId}/figma/files`, { url: url.trim() }),
    onSuccess: () => {
      setUrl("");
      refresh();
    },
    onError: (err) => toast.error(errorMessage(err)),
  });

  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2 text-base">
          <Link2 className="size-4" />
          Figma
        </CardTitle>
        <CardDescription>
          {figma.data?.connected
            ? `Connected as ${figma.data.handle ?? "a Figma user"}. Add a file link, then pick the frames to import.`
            : "Connect with a Figma personal access token (read-only file scope). It is stored encrypted and never shown again."}
        </CardDescription>
      </CardHeader>
      <CardContent className="grid gap-3">
        {figma.isPending ? (
          <LoadingRows rows={1} />
        ) : figma.isError ? (
          <ErrorState error={figma.error} onRetry={() => figma.refetch()} />
        ) : !figma.data.connected ? (
          canAdmin ? (
            <form
              className="flex flex-col gap-2 sm:flex-row"
              onSubmit={(e) => {
                e.preventDefault();
                connect.mutate();
              }}
            >
              <Input
                type="password"
                autoComplete="off"
                aria-label="Figma personal access token"
                placeholder="figd_…"
                minLength={10}
                required
                value={token}
                onChange={(e) => setToken(e.target.value)}
              />
              <Button type="submit" loading={connect.isPending}>
                Connect
              </Button>
            </form>
          ) : (
            <p className="text-sm text-muted-foreground">A project admin can connect Figma.</p>
          )
        ) : (
          <>
            {canEdit && (
              <form
                className="flex flex-col gap-2 sm:flex-row"
                onSubmit={(e) => {
                  e.preventDefault();
                  addFile.mutate();
                }}
              >
                <Input
                  type="url"
                  aria-label="Figma file link"
                  placeholder="https://www.figma.com/design/…"
                  required
                  value={url}
                  onChange={(e) => setUrl(e.target.value)}
                />
                <Button type="submit" variant="outline" loading={addFile.isPending}>
                  Add file
                </Button>
              </form>
            )}
            {figma.data.files.map((f) => (
              <FigmaFileCard key={f.id} projectId={projectId} file={f} moduleId={moduleId} canEdit={canEdit} onStarted={onStarted} />
            ))}
            {canAdmin && (
              <Button variant="ghost" size="sm" className="justify-self-start" loading={disconnect.isPending} onClick={() => disconnect.mutate()}>
                Disconnect Figma
              </Button>
            )}
          </>
        )}
      </CardContent>
    </Card>
  );
}

export default function DesignsPage() {
  const { project, canEdit, canAdmin } = useCurrentProject();
  const queryClient = useQueryClient();
  const modules = useModules(project.id);
  const ai = useAIStatus();
  const jobs = useJobs(project.id);
  const [moduleId, setModuleId] = useState("");
  const screens = useScreens(project.id, { module_id: moduleId || undefined });
  const [openId, setOpenId] = useState<string | null>(null);
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [startedJob, setStartedJob] = useState<string | null>(null);
  const [dismissed, setDismissed] = useState<string | null>(null);
  const fileInput = useRef<HTMLInputElement>(null);
  const aiReady = ai.data?.llm.configured ?? false;
  const panelJob = startedJob ?? jobs.data?.find((j) => j.kind === "design_analysis" || j.kind === "design_import")?.id ?? null;
  const moduleName = (id: string | null) => modules.data?.find((m) => m.id === id)?.name ?? "No module";

  const onStarted = (job: Job) => {
    setDismissed(null);
    setStartedJob(job.id);
    queryClient.invalidateQueries({ queryKey: keys.jobs(project.id) });
    queryClient.invalidateQueries({ queryKey: ["project", project.id, "screens"] });
  };

  const upload = useMutation({
    mutationFn: (files: File[]) => {
      const form = new FormData();
      for (const f of files) form.append("files", f);
      if (moduleId) form.append("module_id", moduleId);
      return api.upload<{ screens: DesignScreen[]; job: Job | null }>(`/projects/${project.id}/design-screens`, form);
    },
    onSuccess: (res) => {
      queryClient.invalidateQueries({ queryKey: ["project", project.id, "screens"] });
      if (res.job) onStarted(res.job);
      toast.success(`${res.screens.length} screen(s) uploaded${res.job ? "; analysis started" : ""}`);
    },
    onError: (err) => toast.error(errorMessage(err)),
  });
  const analyze = useMutation({
    mutationFn: (ids: string[]) => api.post<Job>(`/projects/${project.id}/design-screens/analyze`, { screen_ids: ids }),
    onSuccess: (job) => {
      setSelected(new Set());
      onStarted(job);
    },
    onError: (err) => toast.error(errorMessage(err)),
  });
  const rows = screens.data ?? [];

  return (
    <>
      {ai.data && !aiReady && (
        <p className="mb-4 rounded-md border px-3 py-2 text-sm text-muted-foreground">
          Screen analysis is off because no language model is configured. Screens are still stored and can be analysed
          once an administrator sets <code className="font-mono">LLM_PROVIDER</code>.
        </p>
      )}
      {panelJob && panelJob !== dismissed && (
        <JobPanel
          projectId={project.id}
          jobId={panelJob}
          running="Working on screens…"
          refresh={["screens"]}
          done={(r) => `${(r.analyzed as number) ?? 0} screen(s) analysed${r.failed ? `, ${r.failed as number} failed` : ""}${r.imported !== undefined ? ` · ${r.imported as number} imported` : ""}`}
          onDismiss={() => {
            setDismissed(panelJob);
            setStartedJob(null);
          }}
        />
      )}
      <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_22rem]">
        <section className="grid content-start gap-3">
          <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
            <Select aria-label="Module" className="sm:w-48" value={moduleId} onChange={(e) => setModuleId(e.target.value)}>
              <option value="">All modules</option>
              {modules.data?.map((m) => (
                <option key={m.id} value={m.id}>
                  {m.name}
                </option>
              ))}
            </Select>
            {canEdit && (
              <div className="flex gap-2">
                {selected.size > 0 && (
                  <Button variant="outline" disabled={!aiReady} loading={analyze.isPending} onClick={() => analyze.mutate([...selected])}>
                    <Sparkles />
                    Analyse {selected.size}
                  </Button>
                )}
                <input
                  ref={fileInput}
                  type="file"
                  multiple
                  accept={IMAGE_TYPES}
                  className="hidden"
                  aria-label="Screenshots"
                  data-testid="screens-input"
                  onChange={(e) => {
                    const files = [...(e.target.files ?? [])];
                    e.target.value = "";
                    if (files.length) upload.mutate(files);
                  }}
                />
                <Button loading={upload.isPending} onClick={() => fileInput.current?.click()}>
                  <Upload />
                  Upload screenshots
                </Button>
              </div>
            )}
          </div>
          {screens.isPending ? (
            <LoadingRows />
          ) : screens.isError ? (
            <ErrorState error={screens.error} onRetry={() => screens.refetch()} />
          ) : rows.length === 0 ? (
            <EmptyState
              icon={Frame}
              title="No screens yet"
              description="Upload screenshots in flow order, or import frames from Figma. Each screen is analysed into components, states and open questions for you to review."
            />
          ) : (
            <Table>
              <THead>
                <TR>
                  {canEdit && <TH className="w-8" />}
                  <TH className="w-10">#</TH>
                  <TH>Screen</TH>
                  <TH className="hidden md:table-cell">Components</TH>
                  <TH>Status</TH>
                </TR>
              </THead>
              <TBody>
                {rows.map((s) => (
                  <TR key={s.id}>
                    {canEdit && (
                      <TD>
                        <input
                          type="checkbox"
                          aria-label={`Select ${s.name}`}
                          disabled={s.status === "analyzing"}
                          checked={selected.has(s.id)}
                          onChange={(e) =>
                            setSelected((cur) => {
                              const next = new Set(cur);
                              if (e.target.checked) next.add(s.id);
                              else next.delete(s.id);
                              return next;
                            })
                          }
                        />
                      </TD>
                    )}
                    <TD className="text-xs text-muted-foreground">{s.position}</TD>
                    <TD>
                      <button className="text-left font-medium hover:underline" onClick={() => setOpenId(s.id)}>
                        {s.name}
                      </button>
                      <span className="block text-xs text-muted-foreground">
                        {s.source === "figma" ? "Figma" : s.filename} · {moduleName(s.module_id)} · {timeAgo(s.updated_at)}
                      </span>
                    </TD>
                    <TD className="hidden md:table-cell text-sm">
                      {s.component_count}
                      {s.unknown_count > 0 && <span className="text-muted-foreground"> · {s.unknown_count} with unknowns</span>}
                    </TD>
                    <TD>
                      <ScreenStatusBadge status={s.status} />
                    </TD>
                  </TR>
                ))}
              </TBody>
            </Table>
          )}
        </section>
        <aside>
          <FigmaCard projectId={project.id} moduleId={moduleId} canEdit={canEdit} canAdmin={canAdmin} onStarted={onStarted} />
        </aside>
      </div>
      <ScreenDialog projectId={project.id} screenId={openId} modules={modules.data ?? []} canEdit={canEdit} onClose={() => setOpenId(null)} />
    </>
  );
}
