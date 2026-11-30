"use client";

import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { toast } from "sonner";

import { EvidenceList } from "@/components/qa/evidence-list";
import { ConfirmedBadge, GapStatusBadge, PriorityBadge } from "@/components/shared/badges";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Field, Input, Select, Textarea } from "@/components/ui/form";
import { api, errorMessage } from "@/lib/api";
import type { Gap, Module } from "@/lib/types";
import { GAP_CATEGORY_LABELS, GAP_STATUS_LABELS, PRIORITY_LABELS } from "@/lib/utils";
import { CommentsPanel } from "@/components/collab/comments-panel";

interface Props {
  projectId: string;
  gap: Gap;
  modules: Module[];
  canEdit: boolean;
  onClose: () => void;
}

const FIELDS = ["title", "description", "impact", "suggestion", "priority", "category", "basis", "module_id", "status", "resolution_note"] as const;
type Draft = Record<(typeof FIELDS)[number], string>;

const toDraft = (g: Gap): Draft =>
  Object.fromEntries(FIELDS.map((f) => [f, (g[f] as string | null) ?? ""])) as Draft;

/** Review one gap: read its evidence, correct it, and move it through the review statuses. */
export function GapDialog({ projectId, gap, modules, canEdit, onClose }: Props) {
  const queryClient = useQueryClient();
  const [draft, setDraft] = useState(() => toDraft(gap)); // keyed by gap id in the parent, so this resets per gap
  const [saving, setSaving] = useState(false);
  const set = (k: keyof Draft) => (e: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement | HTMLSelectElement>) =>
    setDraft({ ...draft, [k]: e.target.value });

  const save = async () => {
    const before = toDraft(gap);
    const changes = Object.fromEntries(
      FIELDS.filter((f) => draft[f] !== before[f]).map((f) => [f, draft[f] === "" && (f === "module_id" || f === "resolution_note") ? null : draft[f]]),
    );
    if (Object.keys(changes).length === 0) return onClose();
    setSaving(true);
    try {
      await api.patch(`/projects/${projectId}/gaps/${gap.id}`, changes, gap.version);
      queryClient.invalidateQueries({ queryKey: ["project", projectId, "gaps"] });
      toast.success(`${gap.key} saved`);
      onClose();
    } catch (err) {
      toast.error(errorMessage(err));
    } finally {
      setSaving(false);
    }
  };

  return (
    <Dialog open onOpenChange={(open) => !open && onClose()}>
      <DialogContent wide>
        <DialogHeader>
          <DialogTitle className="flex flex-wrap items-center gap-2">
            <span className="font-mono text-sm">{gap.key}</span> {gap.title}
          </DialogTitle>
          <DialogDescription className="flex flex-wrap items-center gap-2">
            <GapStatusBadge status={gap.status} /> <PriorityBadge priority={gap.priority} /> <ConfirmedBadge basis={gap.basis} />
            {gap.possible_duplicate_key && <span>Similar to {gap.possible_duplicate_key}</span>}
          </DialogDescription>
        </DialogHeader>
        <div className="grid gap-4 md:grid-cols-2">
          <fieldset disabled={!canEdit} className="grid content-start gap-3">
            <Field label="Title" htmlFor="gap-title">
              <Input id="gap-title" value={draft.title} onChange={set("title")} />
            </Field>
            <Field label="Description" htmlFor="gap-description">
              <Textarea id="gap-description" rows={3} value={draft.description} onChange={set("description")} />
            </Field>
            <Field label="Impact" htmlFor="gap-impact">
              <Textarea id="gap-impact" rows={2} value={draft.impact} onChange={set("impact")} />
            </Field>
            <Field label="Suggestion" htmlFor="gap-suggestion">
              <Textarea id="gap-suggestion" rows={2} value={draft.suggestion} onChange={set("suggestion")} />
            </Field>
            <div className="grid grid-cols-2 gap-3">
              <Field label="Status" htmlFor="gap-status">
                <Select id="gap-status" value={draft.status} onChange={set("status")}>
                  {Object.entries(GAP_STATUS_LABELS).map(([v, l]) => (
                    <option key={v} value={v}>
                      {l}
                    </option>
                  ))}
                </Select>
              </Field>
              <Field label="Priority" htmlFor="gap-priority">
                <Select id="gap-priority" value={draft.priority} onChange={set("priority")}>
                  {Object.entries(PRIORITY_LABELS).map(([v, l]) => (
                    <option key={v} value={v}>
                      {l}
                    </option>
                  ))}
                </Select>
              </Field>
              <Field label="Category" htmlFor="gap-category">
                <Select id="gap-category" value={draft.category} onChange={set("category")}>
                  {Object.entries(GAP_CATEGORY_LABELS).map(([v, l]) => (
                    <option key={v} value={v}>
                      {l}
                    </option>
                  ))}
                </Select>
              </Field>
              <Field label="Basis" htmlFor="gap-basis">
                <Select id="gap-basis" value={draft.basis} onChange={set("basis")}>
                  <option value="confirmed">Confirmed</option>
                  <option value="assumption">Assumption</option>
                </Select>
              </Field>
              <Field label="Module" htmlFor="gap-module" className="col-span-2">
                <Select id="gap-module" value={draft.module_id} onChange={set("module_id")}>
                  <option value="">No module</option>
                  {modules.map((m) => (
                    <option key={m.id} value={m.id}>
                      {m.name}
                    </option>
                  ))}
                </Select>
              </Field>
            </div>
            {(draft.status === "resolved" || draft.status === "rejected") && (
              <Field label="Resolution note" htmlFor="gap-note">
                <Textarea id="gap-note" rows={2} value={draft.resolution_note} onChange={set("resolution_note")} />
              </Field>
            )}
          </fieldset>
          <section className="grid content-start gap-2">
            <h3 className="text-sm font-medium">Evidence</h3>
            <EvidenceList refs={gap.evidence} />
          </section>
        </div>
        {canEdit && (
          <div className="flex justify-end gap-2">
            <Button variant="outline" onClick={onClose}>
              Cancel
            </Button>
            <Button loading={saving} onClick={save}>
              Save
            </Button>
          </div>
        )}
        {<CommentsPanel projectId={projectId} entityType="gap" entityId={gap.id} canAssign={canEdit} />}
      </DialogContent>
    </Dialog>
  );
}
