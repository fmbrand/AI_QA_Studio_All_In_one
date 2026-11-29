"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, Pencil, Plus, Trash2, X } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";

import { BasisBadge, ScreenStatusBadge } from "@/components/shared/badges";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Field, Input, Select, Textarea } from "@/components/ui/form";
import { ErrorState, LoadingRows } from "@/components/ui/states";
import { api, errorMessage } from "@/lib/api";
import { useScreen } from "@/lib/queries";
import type { Basis, DesignComponent, DesignScreenDetail, Module } from "@/lib/types";
import { BASIS_LABELS, COMPONENT_TYPES, parseLines } from "@/lib/utils";

interface Props {
  projectId: string;
  screenId: string | null;
  modules: Module[];
  canEdit: boolean;
  onClose: () => void;
}

const lines = (v: string[]) => v.join("\n");

function List({ label, items }: { label: string; items: string[] }) {
  if (items.length === 0) return null;
  return (
    <div>
      <p className="text-xs font-medium text-muted-foreground">{label}</p>
      <ul className="list-disc pl-5">
        {items.map((x) => (
          <li key={x}>{x}</li>
        ))}
      </ul>
    </div>
  );
}

function ComponentEditor({ value, onChange, onRemove }: {
  value: DesignComponent;
  onChange: (c: DesignComponent) => void;
  onRemove: () => void;
}) {
  const set = <K extends keyof DesignComponent>(k: K, v: DesignComponent[K]) => onChange({ ...value, [k]: v });
  return (
    <fieldset className="grid gap-2 rounded-md border p-3 sm:grid-cols-3">
      <Input aria-label="Component name" value={value.name} onChange={(e) => set("name", e.target.value)} />
      <Select aria-label="Component type" value={value.type} onChange={(e) => set("type", e.target.value as DesignComponent["type"])}>
        {COMPONENT_TYPES.map((t) => (
          <option key={t} value={t}>
            {t.replaceAll("_", " ")}
          </option>
        ))}
      </Select>
      <div className="flex gap-2">
        <Select aria-label="Basis" value={value.basis} onChange={(e) => set("basis", e.target.value as Basis)}>
          {Object.entries(BASIS_LABELS).map(([v, l]) => (
            <option key={v} value={v}>
              {l}
            </option>
          ))}
        </Select>
        <Button type="button" variant="ghost" size="icon" aria-label={`Remove ${value.name}`} onClick={onRemove}>
          <Trash2 />
        </Button>
      </div>
      <Textarea
        aria-label="Expected behaviour"
        placeholder="Expected behaviour"
        className="sm:col-span-3"
        rows={2}
        value={value.expected_behavior}
        onChange={(e) => set("expected_behavior", e.target.value)}
      />
      <Textarea
        aria-label="Validations, one per line"
        placeholder="Validations, one per line"
        rows={2}
        value={lines(value.validations)}
        onChange={(e) => set("validations", e.target.value.split("\n"))}
      />
      <Textarea
        aria-label="Edge cases, one per line"
        placeholder="Edge cases, one per line"
        rows={2}
        value={lines(value.edge_cases)}
        onChange={(e) => set("edge_cases", e.target.value.split("\n"))}
      />
      <Textarea
        aria-label="Missing information, one per line"
        placeholder="Missing information, one per line"
        rows={2}
        value={lines(value.missing_information)}
        onChange={(e) => set("missing_information", e.target.value.split("\n"))}
      />
    </fieldset>
  );
}

function Editor({ screen, modules, onSave, onCancel }: {
  screen: DesignScreenDetail;
  modules: Module[];
  onSave: (body: Record<string, unknown>) => Promise<void>;
  onCancel: () => void;
}) {
  const [name, setName] = useState(screen.name);
  const [moduleId, setModuleId] = useState(screen.module_id ?? "");
  const [summary, setSummary] = useState(screen.summary);
  const [questions, setQuestions] = useState(lines(screen.open_questions));
  const [components, setComponents] = useState(screen.components);
  const [saving, setSaving] = useState(false);
  const blank: DesignComponent = {
    name: "New component", type: "other", basis: "observed", expected_behavior: "", user_actions: [],
    validations: [], edge_cases: [], missing_information: [],
  };
  const clean = (v: string[]) => parseLines(v.join("\n"));
  return (
    <form
      className="grid gap-3"
      onSubmit={async (e) => {
        e.preventDefault();
        setSaving(true);
        try {
          await onSave({
            name: name.trim(),
            module_id: moduleId || null,
            summary,
            open_questions: parseLines(questions),
            components: components.map((c) => ({
              ...c,
              validations: clean(c.validations),
              edge_cases: clean(c.edge_cases),
              missing_information: clean(c.missing_information),
            })),
          });
        } finally {
          setSaving(false);
        }
      }}
    >
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label="Screen name" htmlFor="screen-name" required>
          <Input id="screen-name" required maxLength={300} value={name} onChange={(e) => setName(e.target.value)} />
        </Field>
        <Field label="Module" htmlFor="screen-module">
          <Select id="screen-module" value={moduleId} onChange={(e) => setModuleId(e.target.value)}>
            <option value="">No module</option>
            {modules.map((m) => (
              <option key={m.id} value={m.id}>
                {m.name}
              </option>
            ))}
          </Select>
        </Field>
      </div>
      <Field label="Summary" htmlFor="screen-summary">
        <Textarea id="screen-summary" rows={2} value={summary} onChange={(e) => setSummary(e.target.value)} />
      </Field>
      <Field label="Open questions" htmlFor="screen-questions" hint="One per line.">
        <Textarea id="screen-questions" rows={2} value={questions} onChange={(e) => setQuestions(e.target.value)} />
      </Field>
      <div className="grid gap-2">
        <p className="text-sm font-medium">Components</p>
        {components.map((c, i) => (
          <ComponentEditor
            key={c.id ?? `new-${i}`}
            value={c}
            onChange={(next) => setComponents((all) => all.map((x, j) => (j === i ? next : x)))}
            onRemove={() => setComponents((all) => all.filter((_, j) => j !== i))}
          />
        ))}
        <Button type="button" variant="outline" size="sm" className="justify-self-start" onClick={() => setComponents((all) => [...all, blank])}>
          <Plus />
          Add component
        </Button>
      </div>
      <div className="flex justify-end gap-2">
        <Button type="button" variant="outline" onClick={onCancel}>
          Cancel
        </Button>
        <Button type="submit" loading={saving}>
          Save changes
        </Button>
      </div>
    </form>
  );
}

/** One screen: the image beside its analysis, which a QA engineer corrects and approves. */
export function ScreenDialog({ projectId, screenId, modules, canEdit, onClose }: Props) {
  const queryClient = useQueryClient();
  const screen = useScreen(projectId, screenId);
  const [editing, setEditing] = useState(false);
  const image = useQuery({
    queryKey: ["project", projectId, "screen-image", screenId],
    queryFn: () => api.get<{ url: string }>(`/projects/${projectId}/design-screens/${screenId}/image-url`),
    enabled: !!screenId,
    staleTime: 4 * 60_000, // signed URLs last a few minutes
  });
  const refresh = () => {
    queryClient.invalidateQueries({ queryKey: ["project", projectId, "screens"] });
    queryClient.invalidateQueries({ queryKey: ["project", projectId, "screen", screenId] });
  };
  const approve = useMutation({
    mutationFn: (version: number) =>
      api.post(`/projects/${projectId}/design-screens/${screenId}/approve`, undefined, { "If-Match": `"${version}"` }),
    onSuccess: () => {
      refresh();
      toast.success("Analysis approved. It can now be used for gaps and test cases.");
    },
    onError: (err) => toast.error(errorMessage(err)),
  });
  const remove = useMutation({
    mutationFn: () => api.delete(`/projects/${projectId}/design-screens/${screenId}`),
    onSuccess: () => {
      refresh();
      onClose();
      toast.success("Screen deleted");
    },
    onError: (err) => toast.error(errorMessage(err)),
  });
  const s = screen.data;
  const busy = s?.status === "analyzing";

  return (
    <Dialog
      open={!!screenId}
      onOpenChange={(open) => {
        if (!open) {
          setEditing(false);
          onClose();
        }
      }}
    >
      <DialogContent wide className="max-w-6xl">
        <DialogHeader>
          <DialogTitle className="flex flex-wrap items-center gap-2">
            {s?.name ?? "Screen"} {s && <ScreenStatusBadge status={s.status} />}
          </DialogTitle>
          <DialogDescription>
            Observed = visible in the design. Inferred = the AI assumed it. Unknown = the design does not say.
          </DialogDescription>
        </DialogHeader>
        {screen.isPending ? (
          <LoadingRows />
        ) : screen.isError ? (
          <ErrorState error={screen.error} onRetry={() => screen.refetch()} />
        ) : (
          s && (
            <div className="grid gap-4 lg:grid-cols-[minmax(0,2fr)_minmax(0,3fr)]">
              <div className="max-h-[70vh] overflow-auto rounded-md border bg-muted/30">
                {image.data ? (
                  // eslint-disable-next-line @next/next/no-img-element -- signed, short-lived API URL
                  <img src={image.data.url} alt={`Screenshot of ${s.name}`} className="w-full" />
                ) : (
                  <LoadingRows rows={2} />
                )}
              </div>
              <div className="grid content-start gap-3 text-sm">
                {s.error && <p className="rounded-md border border-destructive/50 px-3 py-2 text-destructive">{s.error}</p>}
                {editing ? (
                  <Editor
                    screen={s}
                    modules={modules}
                    onCancel={() => setEditing(false)}
                    onSave={async (body) => {
                      try {
                        await api.patch(`/projects/${projectId}/design-screens/${s.id}`, body, s.version);
                        refresh();
                        setEditing(false);
                        toast.success("Saved");
                      } catch (err) {
                        toast.error(errorMessage(err));
                      }
                    }}
                  />
                ) : (
                  <>
                    {canEdit && !busy && (
                      <div className="flex flex-wrap gap-2">
                        {s.status === "draft" && (
                          <Button size="sm" loading={approve.isPending} onClick={() => approve.mutate(s.version)}>
                            <CheckCircle2 />
                            Approve analysis
                          </Button>
                        )}
                        <Button size="sm" variant="outline" onClick={() => setEditing(true)}>
                          <Pencil />
                          Edit
                        </Button>
                        <Button size="sm" variant="ghost" loading={remove.isPending} onClick={() => confirm("Delete this screen?") && remove.mutate()}>
                          <X />
                          Delete
                        </Button>
                      </div>
                    )}
                    {s.status === "pending" && (
                      <p className="text-muted-foreground">Not analysed yet. Analyse it with AI, or use Edit to describe it by hand.</p>
                    )}
                    {busy && <p className="text-muted-foreground">Analysing…</p>}
                    {s.summary && <p>{s.summary}</p>}
                    {s.states?.loading && (
                      <p className="text-xs text-muted-foreground">
                        Loading state: {s.states.loading.replace("_", " ")} · Empty state: {s.states.empty.replace("_", " ")} ·
                        Error state: {s.states.error.replace("_", " ")}
                      </p>
                    )}
                    <List label="Flows" items={s.flows} />
                    <List label="Open questions" items={s.open_questions} />
                    {s.components.length > 0 && (
                      <ul className="grid gap-2" aria-label="Components">
                        {s.components.map((c) => (
                          <li key={c.id} className="grid gap-1 rounded-md border p-3">
                            <p className="flex flex-wrap items-center gap-2 font-medium">
                              {c.name}
                              <span className="text-xs font-normal text-muted-foreground">{c.type.replaceAll("_", " ")}</span>
                              <BasisBadge basis={c.basis} />
                            </p>
                            {c.expected_behavior && <p>{c.expected_behavior}</p>}
                            <List label="Validations" items={c.validations} />
                            <List label="Edge cases" items={c.edge_cases} />
                            <List label="Missing information" items={c.missing_information} />
                          </li>
                        ))}
                      </ul>
                    )}
                  </>
                )}
              </div>
            </div>
          )
        )}
      </DialogContent>
    </Dialog>
  );
}
