"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { KeyRound, Plus, ServerCog, ShieldCheck, ShieldOff, Trash2, X } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Field, Input, Select } from "@/components/ui/form";
import { EmptyState, ErrorState, LoadingRows } from "@/components/ui/states";
import { api, errorMessage } from "@/lib/api";
import { useEnvironments } from "@/lib/queries";
import type { TestEnvironment } from "@/lib/types";

const CAPTURE = {
  screenshot: ["only-on-failure", "on", "off"],
  trace: ["retain-on-failure", "on", "off"],
  video: ["off", "retain-on-failure", "on"],
} as const;

interface Draft {
  name: string;
  base_url: string;
  allowed_hosts: string;
  capture: Record<keyof typeof CAPTURE, string>;
  secrets: { name: string; value: string }[];
  removed: string[];
}

const blank: Draft = {
  name: "",
  base_url: "",
  allowed_hosts: "",
  capture: { screenshot: "only-on-failure", trace: "retain-on-failure", video: "off" },
  secrets: [{ name: "E2E_USERNAME", value: "" }, { name: "E2E_PASSWORD", value: "" }],
  removed: [],
};

function EnvironmentDialog({ projectId, env, onClose }: { projectId: string; env: TestEnvironment | null; onClose: () => void }) {
  const queryClient = useQueryClient();
  const [d, setD] = useState<Draft>(() =>
    env
      ? { name: env.name, base_url: env.base_url, allowed_hosts: env.allowed_hosts.join(", "), capture: env.capture,
          secrets: [], removed: [] }
      : blank,
  );
  const save = useMutation({
    mutationFn: () => {
      const secrets: Record<string, string | null> = Object.fromEntries(
        d.secrets.filter((s) => s.name.trim() && s.value).map((s) => [s.name.trim().toUpperCase(), s.value]),
      );
      for (const name of d.removed) secrets[name] = null;
      const body = {
        name: d.name.trim(),
        base_url: d.base_url.trim(),
        allowed_hosts: d.allowed_hosts.split(",").map((h) => h.trim()).filter(Boolean),
        capture: d.capture,
        secrets,
      };
      return env
        ? api.patch(`/projects/${projectId}/environments/${env.id}`, body, env.version)
        : api.post(`/projects/${projectId}/environments`, body);
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["project", projectId, "environments"] });
      toast.success(env ? "Environment saved" : "Environment added. Authorize it before running scripts on it.");
      onClose();
    },
    onError: (err) => toast.error(errorMessage(err)),
  });

  return (
    <Dialog open onOpenChange={(open) => !open && onClose()}>
      <DialogContent wide>
        <DialogHeader>
          <DialogTitle>{env ? `Edit ${env.name}` : "Add environment"}</DialogTitle>
          <DialogDescription>
            Scripts and the explore agent can reach only this base URL and the extra hosts you list. Changing either
            removes the authorization.
          </DialogDescription>
        </DialogHeader>
        <form
          className="grid gap-3"
          onSubmit={(e) => {
            e.preventDefault();
            save.mutate();
          }}
        >
          <div className="grid gap-3 sm:grid-cols-2">
            <Field label="Name" htmlFor="env-name" required>
              <Input id="env-name" required maxLength={120} value={d.name} onChange={(e) => setD({ ...d, name: e.target.value })} />
            </Field>
            <Field label="Base URL" htmlFor="env-url" required hint="localhost works: the sandbox reaches this machine.">
              <Input id="env-url" type="url" required placeholder="https://staging.example.com" value={d.base_url}
                onChange={(e) => setD({ ...d, base_url: e.target.value })} />
            </Field>
          </div>
          <Field label="Other allowed hosts" htmlFor="env-hosts" hint="Comma separated, e.g. an auth or CDN host. Everything else is blocked.">
            <Input id="env-hosts" value={d.allowed_hosts} onChange={(e) => setD({ ...d, allowed_hosts: e.target.value })} />
          </Field>
          <div className="grid grid-cols-3 gap-3">
            {(Object.keys(CAPTURE) as (keyof typeof CAPTURE)[]).map((k) => (
              <Field key={k} label={k[0].toUpperCase() + k.slice(1)} htmlFor={`env-${k}`}>
                <Select id={`env-${k}`} value={d.capture[k]} onChange={(e) => setD({ ...d, capture: { ...d.capture, [k]: e.target.value } })}>
                  {CAPTURE[k].map((v) => (
                    <option key={v} value={v}>
                      {v.replaceAll("-", " ")}
                    </option>
                  ))}
                </Select>
              </Field>
            ))}
          </div>
          <fieldset className="grid gap-2 rounded-md border p-3">
            <legend className="px-1 text-sm font-medium">Secrets</legend>
            <p className="text-xs text-muted-foreground">
              Stored encrypted and never shown again. Scripts read them as <code>process.env.E2E_…</code>; the explore
              agent types them through placeholders, so the AI never sees the values.
            </p>
            {env?.secret_names.filter((n) => !d.removed.includes(n)).map((n) => (
              <div key={n} className="flex items-center gap-2 text-sm">
                <KeyRound className="size-4 text-muted-foreground" />
                <code className="flex-1">{n}</code>
                <span className="text-xs text-muted-foreground">set</span>
                <Button type="button" variant="ghost" size="icon" aria-label={`Remove ${n}`} onClick={() => setD({ ...d, removed: [...d.removed, n] })}>
                  <X />
                </Button>
              </div>
            ))}
            {d.secrets.map((s, i) => (
              <div key={i} className="grid grid-cols-[1fr_1fr_auto] gap-2">
                <Input aria-label="Secret name" placeholder="E2E_NAME" value={s.name}
                  onChange={(e) => setD({ ...d, secrets: d.secrets.map((x, j) => (j === i ? { ...x, name: e.target.value } : x)) })} />
                <Input aria-label={`Value for ${s.name || "secret"}`} type="password" autoComplete="new-password" value={s.value}
                  onChange={(e) => setD({ ...d, secrets: d.secrets.map((x, j) => (j === i ? { ...x, value: e.target.value } : x)) })} />
                <Button type="button" variant="ghost" size="icon" aria-label="Remove row" onClick={() => setD({ ...d, secrets: d.secrets.filter((_, j) => j !== i) })}>
                  <X />
                </Button>
              </div>
            ))}
            <Button type="button" variant="outline" size="sm" className="justify-self-start"
              onClick={() => setD({ ...d, secrets: [...d.secrets, { name: "E2E_", value: "" }] })}>
              <Plus />
              Add secret
            </Button>
          </fieldset>
          <DialogFooter>
            <Button type="button" variant="outline" onClick={onClose}>
              Cancel
            </Button>
            <Button type="submit" loading={save.isPending}>
              Save
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}

export function EnvironmentsPanel({ projectId, canAdmin }: { projectId: string; canAdmin: boolean }) {
  const queryClient = useQueryClient();
  const envs = useEnvironments(projectId);
  const [editing, setEditing] = useState<TestEnvironment | "new" | null>(null);
  const refresh = () => queryClient.invalidateQueries({ queryKey: ["project", projectId, "environments"] });
  const authorize = useMutation({
    mutationFn: (e: TestEnvironment) =>
      api.post(`/projects/${projectId}/environments/${e.id}/authorize`, { authorized: !e.authorized }, { "If-Match": `"${e.version}"` }),
    onSuccess: refresh,
    onError: (err) => toast.error(errorMessage(err)),
  });
  const remove = useMutation({
    mutationFn: (e: TestEnvironment) => api.delete(`/projects/${projectId}/environments/${e.id}`),
    onSuccess: refresh,
    onError: (err) => toast.error(errorMessage(err)),
  });

  return (
    <section className="grid gap-3">
      <div className="flex items-center justify-between gap-2">
        <p className="text-sm text-muted-foreground">
          Where scripts may run. Only a project admin can add and authorize environments.
        </p>
        {canAdmin && (
          <Button onClick={() => setEditing("new")}>
            <Plus />
            Add environment
          </Button>
        )}
      </div>
      {envs.isPending ? (
        <LoadingRows rows={2} />
      ) : envs.isError ? (
        <ErrorState error={envs.error} onRetry={() => envs.refetch()} />
      ) : envs.data.length === 0 ? (
        <EmptyState icon={ServerCog} title="No environments yet" description="Add the staging or test URL your scripts should run against." />
      ) : (
        <ul className="grid gap-3 md:grid-cols-2">
          {envs.data.map((e) => (
            <li key={e.id}>
              <Card>
                <CardContent className="grid gap-2 p-4 text-sm">
                  <div className="flex items-start justify-between gap-2">
                    <div className="min-w-0">
                      <p className="font-medium">{e.name}</p>
                      <p className="truncate text-xs text-muted-foreground">{e.base_url}</p>
                    </div>
                    {e.authorized ? <Badge variant="success">Authorized</Badge> : <Badge variant="warning">Not authorized</Badge>}
                  </div>
                  <p className="text-xs text-muted-foreground">
                    Hosts: {[new URL(e.base_url).hostname, ...e.allowed_hosts].join(", ")} · Secrets:{" "}
                    {e.secret_names.join(", ") || "none"} · Capture: screenshot {e.capture.screenshot}, trace {e.capture.trace}, video{" "}
                    {e.capture.video}
                  </p>
                  {canAdmin && (
                    <div className="flex flex-wrap gap-2">
                      <Button size="sm" variant={e.authorized ? "outline" : "default"} loading={authorize.isPending && authorize.variables?.id === e.id}
                        onClick={() => authorize.mutate(e)}>
                        {e.authorized ? <ShieldOff /> : <ShieldCheck />}
                        {e.authorized ? "Revoke" : "Authorize"}
                      </Button>
                      <Button size="sm" variant="outline" onClick={() => setEditing(e)}>
                        Edit
                      </Button>
                      <Button size="sm" variant="ghost" onClick={() => confirm(`Delete ${e.name}?`) && remove.mutate(e)}>
                        <Trash2 />
                        Delete
                      </Button>
                    </div>
                  )}
                </CardContent>
              </Card>
            </li>
          ))}
        </ul>
      )}
      {editing && (
        <EnvironmentDialog
          key={editing === "new" ? "new" : editing.id}
          projectId={projectId}
          env={editing === "new" ? null : editing}
          onClose={() => setEditing(null)}
        />
      )}
    </section>
  );
}
