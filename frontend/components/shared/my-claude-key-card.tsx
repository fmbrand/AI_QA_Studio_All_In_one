"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { ExternalLink } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Field, Input } from "@/components/ui/form";
import { ErrorState, Skeleton } from "@/components/ui/states";
import { api, errorMessage } from "@/lib/api";
import { keys, useMyAIKey } from "@/lib/queries";
import type { LLMTest, PersonalKey } from "@/lib/types";

const KEYS_PAGE = "https://console.anthropic.com/settings/keys";

/** Every user: their own Claude key. AI tasks they start run on it and bill to their own Anthropic account. */
export function MyClaudeKeyCard() {
  const queryClient = useQueryClient();
  const current = useMyAIKey();
  const [key, setKey] = useState("");
  const [result, setResult] = useState<LLMTest | null>(null);

  const done = (data: PersonalKey, message: string) => {
    queryClient.setQueryData(keys.myAIKey, data);
    queryClient.invalidateQueries({ queryKey: keys.aiStatus });
    setKey("");
    setResult(null);
    toast.success(message);
  };
  const save = useMutation({
    mutationFn: () => api.put<PersonalKey>("/me/ai-key", { api_key: key }),
    onSuccess: (data) => done(data, "Your Claude key is saved. Your AI tasks now use your own account."),
    onError: (err) => toast.error(errorMessage(err)),
  });
  const remove = useMutation({
    mutationFn: () => api.delete("/me/ai-key"),
    onSuccess: () => done({ key_set: false, key_hint: "", updated_at: null }, "Your Claude key is removed"),
    onError: (err) => toast.error(errorMessage(err)),
  });
  const test = useMutation({
    mutationFn: () => api.post<LLMTest>("/me/ai-key/test"),
    onSuccess: setResult,
    onError: (err) => toast.error(errorMessage(err)),
  });

  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2">
          My Claude key {current.data?.key_set && <Badge variant="success">Connected</Badge>}
        </CardTitle>
        <CardDescription>
          Use your own Claude account for the AI work you start. It is billed to your Anthropic account, and nobody else
          can see or use your key.
        </CardDescription>
      </CardHeader>
      <CardContent>
        {current.isPending ? (
          <Skeleton className="h-24" />
        ) : current.isError ? (
          <ErrorState error={current.error} onRetry={() => current.refetch()} />
        ) : (
          <div className="grid gap-3">
            <ol className="grid gap-1 text-sm text-muted-foreground">
              <li>
                1.{" "}
                <a href={KEYS_PAGE} target="_blank" rel="noopener noreferrer" className="inline-flex items-center gap-1 font-medium text-primary underline-offset-4 hover:underline">
                  Get my key <ExternalLink className="size-3.5" aria-hidden />
                </a>{" "}
                (sign in with your Claude email, then <strong>Create key</strong>).
              </li>
              <li>2. Paste it below and save.</li>
            </ol>
            <form
              className="flex flex-col gap-3 sm:flex-row sm:items-end"
              onSubmit={(e) => {
                e.preventDefault();
                if (key.trim()) save.mutate();
              }}
            >
              <Field
                label={current.data.key_set ? "Replace key" : "Claude key"}
                htmlFor="my-claude-key"
                hint={current.data.key_set ? `Saved key ends in …${current.data.key_hint}.` : "Starts with sk-ant-"}
                className="flex-1"
              >
                <Input id="my-claude-key" type="password" autoComplete="off" placeholder="sk-ant-..." value={key} onChange={(e) => setKey(e.target.value)} />
              </Field>
              <Button type="submit" loading={save.isPending} disabled={!key.trim()}>
                Save
              </Button>
            </form>
            {current.data.key_set && (
              <div className="flex flex-wrap gap-2">
                <Button type="button" variant="outline" loading={test.isPending} onClick={() => test.mutate()}>
                  Test my key
                </Button>
                <Button type="button" variant="ghost" loading={remove.isPending} onClick={() => remove.mutate()}>
                  Remove
                </Button>
              </div>
            )}
            {result && (
              <p role="status" className={result.ok ? "text-sm text-success" : "text-sm text-destructive"}>
                {result.ok ? `Works: ${result.model} answered in ${(result.latency_ms / 1000).toFixed(1)} s.` : result.message}
              </p>
            )}
          </div>
        )}
      </CardContent>
    </Card>
  );
}
