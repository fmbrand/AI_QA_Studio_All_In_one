"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Copy, Unplug } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { ErrorState, Skeleton } from "@/components/ui/states";
import { api, API_URL, errorMessage } from "@/lib/api";
import { keys, useConnectorTokens } from "@/lib/queries";
import type { ConnectorToken } from "@/lib/types";
import { timeAgo } from "@/lib/utils";

const MCP_URL = `${API_URL}/api/v1/mcp`;

function desktopConfig(token: string): string {
  // mcp-remote bridges Claude Desktop's local (stdio) servers to this HTTP endpoint; the env var avoids
  // a Windows quoting problem with spaces in arguments.
  return JSON.stringify(
    { mcpServers: { "ai-qa-studio": { command: "npx", args: ["-y", "mcp-remote", MCP_URL, "--header", "Authorization:${AUTH_HEADER}"], env: { AUTH_HEADER: `Bearer ${token}` } } } },
    null,
    2,
  );
}

function CopyBlock({ label, text }: { label: string; text: string }) {
  return (
    <div className="grid gap-1">
      <div className="flex items-center justify-between gap-2">
        <span className="text-sm font-medium">{label}</span>
        <Button type="button" variant="outline" size="sm" onClick={() => navigator.clipboard.writeText(text).then(() => toast.success("Copied"))}>
          <Copy className="size-3.5" aria-hidden /> Copy
        </Button>
      </div>
      <pre className="overflow-x-auto rounded-md border bg-muted px-3 py-2 font-mono text-xs whitespace-pre-wrap break-all">{text}</pre>
    </div>
  );
}

/** Every user: connect their own Claude app (Pro or Max plan, no API key) to their projects. */
export function ConnectClaudeCard() {
  const queryClient = useQueryClient();
  const tokens = useConnectorTokens();
  const [fresh, setFresh] = useState<ConnectorToken | null>(null);

  const create = useMutation({
    mutationFn: () => api.post<ConnectorToken>("/me/connector-tokens", { name: "Claude" }),
    onSuccess: (t) => {
      setFresh(t);
      queryClient.invalidateQueries({ queryKey: keys.connectorTokens });
    },
    onError: (err) => toast.error(errorMessage(err)),
  });
  const revoke = useMutation({
    mutationFn: (id: string) => api.delete(`/me/connector-tokens/${id}`),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: keys.connectorTokens });
      toast.success("Disconnected");
    },
    onError: (err) => toast.error(errorMessage(err)),
  });

  const active = (tokens.data ?? []).filter((t) => !t.revoked_at);

  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2">
          Connect Claude <Badge variant="primary">Pro / Max, no API key</Badge>
        </CardTitle>
        <CardDescription>
          Work on your projects from your own Claude app on your own plan. Ask Claude to read requirements and write test
          cases; they are saved here as drafts for review. Claude acts as you, with your project roles.
        </CardDescription>
      </CardHeader>
      <CardContent className="grid gap-4">
        {fresh?.token ? (
          <div className="grid gap-3 rounded-md border border-primary/40 p-3">
            <p className="text-sm">
              <strong>Pick your Claude app and copy the setup.</strong> It contains your private connection key, shown only
              now. Don&apos;t share it.
            </p>
            <CopyBlock
              label="Claude Desktop: Settings › Developer › Edit Config, paste, save, restart Claude (if the file already has mcpServers, add only the ai-qa-studio entry)"
              text={desktopConfig(fresh.token)}
            />
            <CopyBlock
              label="Claude Code: paste in your terminal once"
              text={`claude mcp add --transport http ai-qa-studio ${MCP_URL} --header "Authorization: Bearer ${fresh.token}"`}
            />
            <p className="text-xs text-muted-foreground">
              Claude Desktop needs Node.js installed (for <code className="font-mono">npx</code>). Then ask Claude, for example:
              &ldquo;List my AI QA Studio projects and write test cases for the coupon requirements.&rdquo;
            </p>
            <div>
              <Button type="button" variant="outline" size="sm" onClick={() => setFresh(null)}>
                Done
              </Button>
            </div>
          </div>
        ) : (
          <div>
            <Button type="button" loading={create.isPending} onClick={() => create.mutate()}>
              {active.length ? "Connect another Claude app" : "Connect Claude"}
            </Button>
          </div>
        )}

        {tokens.isPending ? (
          <Skeleton className="h-10" />
        ) : tokens.isError ? (
          <ErrorState error={tokens.error} onRetry={() => tokens.refetch()} />
        ) : active.length > 0 ? (
          <ul className="grid gap-2">
            {active.map((t) => (
              <li key={t.id} className="flex items-center justify-between gap-2 rounded-md border px-3 py-2 text-sm">
                <span>
                  <span className="font-mono text-xs">{t.prefix}…</span>{" "}
                  <span className="text-muted-foreground">
                    connected {timeAgo(t.created_at)}, {t.last_used_at ? `last used ${timeAgo(t.last_used_at)}` : "not used yet"}
                  </span>
                </span>
                <Button type="button" variant="ghost" size="sm" loading={revoke.isPending && revoke.variables === t.id} onClick={() => revoke.mutate(t.id)}>
                  <Unplug className="size-3.5" aria-hidden /> Disconnect
                </Button>
              </li>
            ))}
          </ul>
        ) : null}
      </CardContent>
    </Card>
  );
}
