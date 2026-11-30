"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { toast } from "sonner";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Field, Input, Select } from "@/components/ui/form";
import { ErrorState, Skeleton } from "@/components/ui/states";
import { api, errorMessage } from "@/lib/api";
import { keys, useLLMSettings } from "@/lib/queries";
import type { LLMProviderName, LLMSettings, LLMTest } from "@/lib/types";

const DEFAULT_MODEL: Record<LLMProviderName, string> = { none: "", anthropic: "claude-opus-5-5", openai: "", ollama: "qwen2.5:7b" };

/** Super admins only: the language model the whole installation uses. Keys go in, never come back out. */
export function LLMSettingsCard() {
  const settings = useLLMSettings();
  if (settings.isPending) return <Skeleton className="h-64" />;
  if (settings.isError) return <ErrorState error={settings.error} onRetry={() => settings.refetch()} />;
  // Re-mount the form whenever fresh settings arrive so it starts from what is saved.
  return <LLMForm key={settings.dataUpdatedAt} s={settings.data} />;
}

function LLMForm({ s }: { s: LLMSettings }) {
  const queryClient = useQueryClient();
  const [v, setV] = useState({ provider: s.provider, model: s.model, auth_mode: s.auth_mode, api_key: "", base_url: s.base_url ?? "", effort: s.effort });
  const [result, setResult] = useState<LLMTest | null>(null);

  const refresh = (data: LLMSettings) => {
    queryClient.setQueryData(keys.llmSettings, data);
    queryClient.invalidateQueries({ queryKey: keys.aiStatus });
    setResult(null);
  };
  const save = useMutation({
    mutationFn: () =>
      api.put<LLMSettings>("/admin/llm", { ...v, api_key: v.api_key || null, base_url: v.base_url.trim() || null }),
    onSuccess: (data) => {
      refresh(data);
      toast.success("AI model saved. It is used from the next AI task on.");
    },
    onError: (err) => toast.error(errorMessage(err)),
  });
  const reset = useMutation({
    mutationFn: () => api.delete("/admin/llm"),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: keys.llmSettings });
      queryClient.invalidateQueries({ queryKey: keys.aiStatus });
      setResult(null);
      toast.success("Using the server environment settings again");
    },
    onError: (err) => toast.error(errorMessage(err)),
  });
  const test = useMutation({
    mutationFn: () => api.post<LLMTest>("/admin/llm/test"),
    onSuccess: setResult,
    onError: (err) => toast.error(errorMessage(err)),
  });

  const sameProvider = s.provider === v.provider && s.source === "settings";
  const needsKey = v.provider === "openai" || (v.provider === "anthropic" && v.auth_mode === "api_key");
  const dirty = (v.api_key !== "" || v.provider !== s.provider || v.model !== s.model || v.auth_mode !== s.auth_mode ||
    v.base_url !== (s.base_url ?? "") || v.effort !== s.effort || s.source === "environment");

  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2">
          AI model <Badge variant="primary">Super admin</Badge>
        </CardTitle>
        <CardDescription>
          The language model every project uses. Saved here it overrides the server environment and applies at once, no restart.
          Keys are stored encrypted and never shown again.
        </CardDescription>
      </CardHeader>
      <CardContent>
          <form
            className="grid gap-3"
            onSubmit={(e) => {
              e.preventDefault();
              save.mutate();
            }}
          >
            <p className="text-xs text-muted-foreground">
              Now: {s.source === "settings" ? "set here" : "from the server environment"}
              {s.updated_by ? ` by ${s.updated_by}` : ""}.
            </p>
            <div className="grid gap-3 sm:grid-cols-2">
              <Field label="Provider" htmlFor="llm-provider">
                <Select
                  id="llm-provider"
                  value={v.provider}
                  onChange={(e) => {
                    const provider = e.target.value as LLMProviderName;
                    setV({ ...v, provider, model: DEFAULT_MODEL[provider], api_key: "", base_url: "" });
                  }}
                >
                  <option value="none">Off (no AI)</option>
                  <option value="anthropic">Claude (Anthropic)</option>
                  <option value="openai">OpenAI or OpenAI-compatible</option>
                  <option value="ollama">Ollama (local, free)</option>
                </Select>
              </Field>
              {v.provider !== "none" && (
                <Field label="Model" htmlFor="llm-model" hint={v.provider === "anthropic" ? "Default: claude-opus-5-5" : undefined}>
                  <Input id="llm-model" maxLength={200} value={v.model} placeholder={v.provider === "openai" ? "e.g. the model id from your provider" : undefined}
                    onChange={(e) => setV({ ...v, model: e.target.value })} />
                </Field>
              )}
            </div>

            {v.provider === "anthropic" && (
              <fieldset className="grid gap-2">
                <legend className="mb-1 text-sm font-medium">Sign-in</legend>
                <label className="flex items-start gap-2 text-sm">
                  <input type="radio" name="llm-auth" className="mt-1" checked={v.auth_mode === "api_key"} onChange={() => setV({ ...v, auth_mode: "api_key" })} />
                  <span>API key <span className="text-muted-foreground">from console.anthropic.com</span></span>
                </label>
                <label className="flex items-start gap-2 text-sm">
                  <input type="radio" name="llm-auth" className="mt-1" checked={v.auth_mode === "account"} onChange={() => setV({ ...v, auth_mode: "account", api_key: "" })} />
                  <span>
                    Anthropic account signed in on the server
                    <span className="block text-xs text-muted-foreground">
                      On the machine running the API and worker, run <code className="font-mono">ant auth login</code> once (opens a browser; use{" "}
                      <code className="font-mono">--no-browser</code> over SSH). Usage is billed to that Anthropic Console organization. Claude.ai
                      Pro/Max chat subscriptions cannot be used by other apps.
                    </span>
                  </span>
                </label>
              </fieldset>
            )}

            {needsKey && (
              <Field
                label="API key"
                htmlFor="llm-key"
                hint={sameProvider && s.key_set ? `A key ending in …${s.key_hint} is saved. Leave empty to keep it.` : undefined}
              >
                <Input id="llm-key" type="password" autoComplete="off" value={v.api_key} onChange={(e) => setV({ ...v, api_key: e.target.value })} />
              </Field>
            )}
            {(v.provider === "openai" || v.provider === "ollama") && (
              <Field
                label="Server URL"
                htmlFor="llm-url"
                hint={v.provider === "openai" ? "Optional. For OpenRouter, Groq, LM Studio and other OpenAI-compatible servers (…/v1)." : "Default: http://localhost:11434/v1"}
              >
                <Input id="llm-url" type="url" value={v.base_url} onChange={(e) => setV({ ...v, base_url: e.target.value })} />
              </Field>
            )}
            {v.provider === "anthropic" && (
              <Field label="Effort" htmlFor="llm-effort" hint="Higher is more thorough and uses more tokens." className="max-w-xs">
                <Select id="llm-effort" value={v.effort} onChange={(e) => setV({ ...v, effort: e.target.value })}>
                  {["low", "medium", "high", "xhigh", "max"].map((x) => (
                    <option key={x} value={x}>{x}</option>
                  ))}
                </Select>
              </Field>
            )}

            <div className="flex flex-wrap gap-2">
              <Button type="submit" loading={save.isPending} disabled={!dirty}>Save</Button>
              <Button type="button" variant="outline" loading={test.isPending} disabled={dirty || s.provider === "none"} onClick={() => test.mutate()}
                title={dirty ? "Save first" : undefined}>
                Test connection
              </Button>
              {s.source === "settings" && (
                <Button type="button" variant="ghost" loading={reset.isPending} onClick={() => reset.mutate()}>Use server environment</Button>
              )}
            </div>
            {result && (
              <p role="status" className={result.ok ? "text-sm text-success" : "text-sm text-destructive"}>
                {result.ok ? `Connected to ${result.provider} · ${result.model} in ${(result.latency_ms / 1000).toFixed(1)} s.` : result.message}
              </p>
            )}
          </form>
      </CardContent>
    </Card>
  );
}
