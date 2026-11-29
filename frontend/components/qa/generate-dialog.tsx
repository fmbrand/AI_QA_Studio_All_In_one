"use client";

import { useMutation } from "@tanstack/react-query";
import { Sparkles } from "lucide-react";
import { useRef, useState } from "react";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Field, Input, Textarea } from "@/components/ui/form";
import { api, errorMessage } from "@/lib/api";
import { useModules, useRequirements } from "@/lib/queries";
import type { Job, TestType } from "@/lib/types";
import { TEST_TYPE_LABELS } from "@/lib/utils";

// crypto.randomUUID exists only on HTTPS/localhost; plain-HTTP LAN installs need the fallback.
const newKey = () => crypto.randomUUID?.() ?? `${Date.now()}-${Math.random().toString(36).slice(2)}`;

function Checklist({ legend, items, picked, onChange }: {
  legend: string;
  items: { id: string; label: string }[];
  picked: Set<string>;
  onChange: (next: Set<string>) => void;
}) {
  if (items.length === 0) return null;
  return (
    <fieldset className="grid max-h-40 gap-1 overflow-y-auto rounded-md border p-2">
      <legend className="px-1 text-sm font-medium">{legend}</legend>
      {items.map((i) => (
        <label key={i.id} className="flex items-center gap-2 text-sm">
          <input
            type="checkbox"
            checked={picked.has(i.id)}
            onChange={(e) => {
              const next = new Set(picked);
              if (e.target.checked) next.add(i.id);
              else next.delete(i.id);
              onChange(next);
            }}
          />
          <span className="truncate">{i.label}</span>
        </label>
      ))}
    </fieldset>
  );
}

export function GenerateDialog({ projectId, open, onOpenChange, onStarted }: {
  projectId: string;
  open: boolean;
  onOpenChange: (open: boolean) => void;
  onStarted: (job: Job) => void;
}) {
  const modules = useModules(projectId);
  const reqs = useRequirements(projectId, { status: "approved" });
  const [moduleIds, setModuleIds] = useState<Set<string>>(new Set());
  const [reqIds, setReqIds] = useState<Set<string>>(new Set());
  const [types, setTypes] = useState<Set<string>>(new Set());
  const [roles, setRoles] = useState("");
  const [maxCount, setMaxCount] = useState(20);
  const [includeGaps, setIncludeGaps] = useState(true);
  const [instructions, setInstructions] = useState("");
  const idempotencyKey = useRef(newKey()); // a double click cannot start (and bill) a second run
  const approved = reqs.data ?? [];

  const start = useMutation({
    mutationFn: () =>
      api.post<Job>(
        `/projects/${projectId}/test-cases/generate`,
        {
          module_ids: [...moduleIds],
          requirement_ids: [...reqIds],
          test_types: [...types] as TestType[],
          roles: roles.split(",").map((r) => r.trim()).filter(Boolean),
          include_gaps: includeGaps,
          max_count: maxCount,
          instructions: instructions.trim() || null,
        },
        { "Idempotency-Key": idempotencyKey.current },
      ),
    onSuccess: (job) => {
      idempotencyKey.current = newKey();
      onStarted(job);
      onOpenChange(false);
      toast.success("Generation started. Results arrive as drafts for review.");
    },
    onError: (err) => toast.error(errorMessage(err)),
  });

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent wide>
        <DialogHeader>
          <DialogTitle>Generate test cases</DialogTitle>
          <DialogDescription>
            Uses approved requirements, approved design analyses and accepted gaps only. Every case must cite one of
            them; uncited cases and titles that do not start with “Verify that” are dropped.
          </DialogDescription>
        </DialogHeader>
        {approved.length === 0 && !reqs.isPending && (
          <p className="rounded-md border border-warning/50 bg-warning/10 px-3 py-2 text-sm">
            No approved requirements yet. Approve some (or approve design analyses) first, or generation has nothing
            to work from.
          </p>
        )}
        <div className="grid gap-3 md:grid-cols-2">
          <Checklist
            legend="Modules (none = all)"
            items={(modules.data ?? []).map((m) => ({ id: m.id, label: m.name }))}
            picked={moduleIds}
            onChange={setModuleIds}
          />
          <Checklist
            legend="Requirements (none = all approved)"
            items={approved.map((r) => ({ id: r.id, label: `${r.key} ${r.current.title}` }))}
            picked={reqIds}
            onChange={setReqIds}
          />
          <Checklist
            legend="Test types (none = model decides)"
            items={Object.entries(TEST_TYPE_LABELS).map(([id, label]) => ({ id, label }))}
            picked={types}
            onChange={setTypes}
          />
          <div className="grid content-start gap-3">
            <Field label="User roles" htmlFor="gen-roles" hint="Comma separated, e.g. customer, admin.">
              <Input id="gen-roles" value={roles} onChange={(e) => setRoles(e.target.value)} />
            </Field>
            <Field label="Maximum test cases" htmlFor="gen-max">
              <Input id="gen-max" type="number" min={1} max={100} value={maxCount} onChange={(e) => setMaxCount(Math.min(100, Math.max(1, Number(e.target.value) || 1)))} />
            </Field>
            <label className="flex items-center gap-2 text-sm">
              <input type="checkbox" checked={includeGaps} onChange={(e) => setIncludeGaps(e.target.checked)} />
              Cover accepted gaps
            </label>
          </div>
        </div>
        <Field label="Instructions (optional)" htmlFor="gen-instructions">
          <Textarea id="gen-instructions" rows={2} maxLength={2000} value={instructions} onChange={(e) => setInstructions(e.target.value)} />
        </Field>
        <DialogFooter>
          <Button variant="outline" onClick={() => onOpenChange(false)}>
            Cancel
          </Button>
          <Button loading={start.isPending} onClick={() => start.mutate()}>
            <Sparkles />
            Generate
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
