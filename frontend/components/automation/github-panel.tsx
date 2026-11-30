"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Copy, GitPullRequest, KeyRound, Trash2 } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Field, Input } from "@/components/ui/form";
import { ErrorState, LoadingRows } from "@/components/ui/states";
import { api, API_URL, errorMessage } from "@/lib/api";
import { useCITokens, useGitHub } from "@/lib/queries";
import type { CIToken, GitHubStatus } from "@/lib/types";
import { timeAgo } from "@/lib/utils";

function Connect({ projectId, current, onDone }: { projectId: string; current: GitHubStatus; onDone: () => void }) {
  const [v, setV] = useState({ token: "", repository: current.repository ?? "", base_branch: current.base_branch ?? "", path: current.path ?? "e2e" });
  const save = useMutation({
    mutationFn: () => api.put(`/projects/${projectId}/github`, { ...v, base_branch: v.base_branch || null }),
    onSuccess: () => {
      toast.success("GitHub connected");
      onDone();
    },
    onError: (err) => toast.error(errorMessage(err)),
  });
  return (
    <form className="grid gap-3" onSubmit={(e) => {
      e.preventDefault();
      save.mutate();
    }}>
      <Field label="Repository" htmlFor="gh-repo" required hint="owner/name">
        <Input id="gh-repo" required placeholder="acme/shop" value={v.repository} onChange={(e) => setV({ ...v, repository: e.target.value })} />
      </Field>
      <Field label="Fine-grained personal access token" htmlFor="gh-token" required
        hint="Only this repository, with Contents, Pull requests and Workflows: read and write. Stored encrypted, never shown again.">
        <Input id="gh-token" type="password" autoComplete="off" required minLength={20} value={v.token} onChange={(e) => setV({ ...v, token: e.target.value })} />
      </Field>
      <div className="grid grid-cols-2 gap-3">
        <Field label="Base branch" htmlFor="gh-branch" hint="Default: the repository's default branch">
          <Input id="gh-branch" value={v.base_branch} onChange={(e) => setV({ ...v, base_branch: e.target.value })} />
        </Field>
        <Field label="Folder" htmlFor="gh-path">
          <Input id="gh-path" value={v.path} onChange={(e) => setV({ ...v, path: e.target.value })} />
        </Field>
      </div>
      <Button type="submit" className="justify-self-start" loading={save.isPending}>Connect</Button>
    </form>
  );
}

function Tokens({ projectId }: { projectId: string }) {
  const queryClient = useQueryClient();
  const tokens = useCITokens(projectId, true);
  const [name, setName] = useState("GitHub Actions");
  const [shown, setShown] = useState<string | null>(null);
  const refresh = () => queryClient.invalidateQueries({ queryKey: ["project", projectId, "ci-tokens"] });
  const create = useMutation({
    mutationFn: () => api.post<CIToken>(`/projects/${projectId}/ci-tokens`, { name: name.trim() }),
    onSuccess: (t) => {
      setShown(t.token ?? null);
      refresh();
    },
    onError: (err) => toast.error(errorMessage(err)),
  });
  const revoke = useMutation({
    mutationFn: (id: string) => api.delete(`/projects/${projectId}/ci-tokens/${id}`),
    onSuccess: refresh,
    onError: (err) => toast.error(errorMessage(err)),
  });
  return (
    <div className="grid gap-3 text-sm">
      {shown && (
        <div className="grid gap-2 rounded-md border border-warning/50 bg-warning/10 p-3">
          <p className="font-medium">Copy this token now. It is not shown again.</p>
          <div className="flex gap-2">
            <Input readOnly aria-label="New CI token" className="font-mono text-xs" value={shown} />
            <Button variant="outline" size="icon" aria-label="Copy token" onClick={() => navigator.clipboard.writeText(shown).then(() => toast.success("Copied"))}>
              <Copy />
            </Button>
          </div>
          <p className="text-xs">Save it in the repository as the secret <code>AIQA_TOKEN</code>.</p>
        </div>
      )}
      <form className="flex gap-2" onSubmit={(e) => {
        e.preventDefault();
        create.mutate();
      }}>
        <Input aria-label="Token name" value={name} maxLength={120} onChange={(e) => setName(e.target.value)} />
        <Button type="submit" variant="outline" loading={create.isPending} disabled={!name.trim()}>
          <KeyRound />
          Create CI token
        </Button>
      </form>
      {tokens.isPending ? <LoadingRows rows={1} /> : tokens.isError ? <ErrorState error={tokens.error} /> : (
        <ul className="grid gap-1">
          {tokens.data.map((t) => (
            <li key={t.id} className="flex items-center gap-2">
              <code className="text-xs">{t.prefix}…</code>
              <span className="flex-1">{t.name}</span>
              <span className="text-xs text-muted-foreground">{t.last_used_at ? `used ${timeAgo(t.last_used_at)}` : "never used"}</span>
              {t.revoked_at ? <Badge variant="outline">Revoked</Badge> : (
                <Button variant="ghost" size="icon" aria-label={`Revoke ${t.name}`} onClick={() => revoke.mutate(t.id)}>
                  <Trash2 />
                </Button>
              )}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

export function GitHubPanel({ projectId, canAdmin }: { projectId: string; canAdmin: boolean }) {
  const queryClient = useQueryClient();
  const gh = useGitHub(projectId);
  const [editing, setEditing] = useState(false);
  const disconnect = useMutation({
    mutationFn: () => api.delete(`/projects/${projectId}/github`),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["project", projectId, "github"] }),
    onError: (err) => toast.error(errorMessage(err)),
  });
  const done = () => {
    setEditing(false);
    queryClient.invalidateQueries({ queryKey: ["project", projectId, "github"] });
  };
  return (
    <div className="grid gap-4 lg:grid-cols-2">
      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2 text-base"><GitPullRequest className="size-4" />GitHub repository</CardTitle>
          <CardDescription>
            Approved scripts are opened as a pull request with a GitHub Actions workflow that runs them and reports the
            results back here as runs.
          </CardDescription>
        </CardHeader>
        <CardContent className="grid gap-3 text-sm">
          {gh.isPending ? <LoadingRows rows={1} /> : gh.isError ? <ErrorState error={gh.error} /> : gh.data.connected && !editing ? (
            <>
              <p>
                <span className="font-medium">{gh.data.repository}</span> · base <code>{gh.data.base_branch}</code> · folder{" "}
                <code>{gh.data.path}/</code>{gh.data.login && ` · as ${gh.data.login}`}
              </p>
              {canAdmin && (
                <div className="flex gap-2">
                  <Button size="sm" variant="outline" onClick={() => setEditing(true)}>Change</Button>
                  <Button size="sm" variant="ghost" loading={disconnect.isPending} onClick={() => disconnect.mutate()}>Disconnect</Button>
                </div>
              )}
            </>
          ) : canAdmin ? (
            <Connect projectId={projectId} current={gh.data} onDone={done} />
          ) : (
            <p className="text-muted-foreground">A project admin can connect a repository.</p>
          )}
        </CardContent>
      </Card>
      <Card>
        <CardHeader>
          <CardTitle className="text-base">CI results</CardTitle>
          <CardDescription>
            In the repository set the variables <code>AIQA_URL</code> (<code>{API_URL}</code>, reachable from GitHub) and{" "}
            <code>AIQA_BASE_URL</code> (the site to test), optionally <code>AIQA_ALLOWED_HOSTS</code>, and the secret{" "}
            <code>AIQA_TOKEN</code> plus any <code>E2E_*</code> secrets the scripts use.
          </CardDescription>
        </CardHeader>
        <CardContent>
          {canAdmin ? <Tokens projectId={projectId} /> : <p className="text-sm text-muted-foreground">A project admin manages CI tokens.</p>}
        </CardContent>
      </Card>
    </div>
  );
}
