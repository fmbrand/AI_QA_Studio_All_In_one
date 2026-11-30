"use client";

import { useState } from "react";

import { Button } from "@/components/ui/button";
import { Field, Input, Select, Textarea } from "@/components/ui/form";
import { ApiError } from "@/lib/api";
import type { Module, Requirement, TestCaseInput, TestCaseVersion } from "@/lib/types";
import { parseLines, PRIORITY_LABELS, TEST_TYPE_LABELS } from "@/lib/utils";

export const TITLE_PREFIX = "Verify that ";

interface Props {
  initial?: TestCaseVersion;
  modules: Module[];
  requirements: Requirement[];
  submitLabel: string;
  onSubmit: (input: TestCaseInput) => Promise<void>;
  onCancel: () => void;
}

export function TestCaseForm({ initial, modules, requirements, submitLabel, onSubmit, onCancel }: Props) {
  const [v, setV] = useState({
    title: initial?.title ?? TITLE_PREFIX,
    expected_result: initial?.expected_result ?? "",
    module_id: initial?.module_id ?? "",
    test_type: initial?.test_type ?? "functional",
    priority: initial?.priority ?? "medium",
    user_role: initial?.user_role ?? "",
    preconditions: initial?.preconditions ?? "",
    steps: (initial?.steps ?? []).join("\n"),
  });
  const [reqIds, setReqIds] = useState<Set<string>>(
    () => new Set((initial?.source_refs ?? []).filter((r) => r.type === "requirement" && r.requirement_id).map((r) => r.requirement_id!)),
  );
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const set = (k: keyof typeof v) => (e: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement | HTMLSelectElement>) =>
    setV({ ...v, [k]: e.target.value });
  const titleError = !v.title.startsWith(TITLE_PREFIX) || v.title.trim().length <= TITLE_PREFIX.length + 3
    ? 'Start with "Verify that" and say what is checked.'
    : null;

  return (
    <form
      className="grid gap-3"
      onSubmit={async (e) => {
        e.preventDefault();
        if (titleError) return setError(titleError);
        setSaving(true);
        setError(null);
        try {
          await onSubmit({
            requirement_ids: [...reqIds],
            title: v.title.trim(),
            expected_result: v.expected_result.trim(),
            module_id: v.module_id || null,
            test_type: v.test_type,
            priority: v.priority,
            user_role: v.user_role.trim() || null,
            preconditions: v.preconditions.trim(),
            steps: parseLines(v.steps),
          });
        } catch (err) {
          setError(err instanceof ApiError ? err.message : "Could not save the test case.");
        } finally {
          setSaving(false);
        }
      }}
    >
      <Field label="Title" htmlFor="tc-title" required error={error ?? undefined} hint='Always starts with "Verify that".'>
        <Input id="tc-title" required maxLength={400} value={v.title} onChange={set("title")} />
      </Field>
      <Field label="Expected result" htmlFor="tc-expected" required>
        <Textarea id="tc-expected" required rows={2} maxLength={5000} value={v.expected_result} onChange={set("expected_result")} />
      </Field>
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label="Module" htmlFor="tc-module">
          <Select id="tc-module" value={v.module_id} onChange={set("module_id")}>
            <option value="">No module</option>
            {modules.map((m) => (
              <option key={m.id} value={m.id}>
                {m.name}
              </option>
            ))}
          </Select>
        </Field>
        <Field label="User role" htmlFor="tc-role">
          <Input id="tc-role" maxLength={120} value={v.user_role} onChange={set("user_role")} />
        </Field>
        <Field label="Type" htmlFor="tc-type">
          <Select id="tc-type" value={v.test_type} onChange={set("test_type")}>
            {Object.entries(TEST_TYPE_LABELS).map(([k, l]) => (
              <option key={k} value={k}>
                {l}
              </option>
            ))}
          </Select>
        </Field>
        <Field label="Priority" htmlFor="tc-priority">
          <Select id="tc-priority" value={v.priority} onChange={set("priority")}>
            {Object.entries(PRIORITY_LABELS).map(([k, l]) => (
              <option key={k} value={k}>
                {l}
              </option>
            ))}
          </Select>
        </Field>
      </div>
      {requirements.length > 0 && (
        <details open={reqIds.size > 0}>
          <summary className="cursor-pointer text-sm font-medium">Requirements it tests ({reqIds.size})</summary>
          <fieldset className="mt-2 grid max-h-40 gap-1 overflow-y-auto rounded-md border p-2" aria-label="Requirements it tests">
            {requirements.map((r) => (
              <label key={r.id} className="flex items-center gap-2 text-sm">
                <input type="checkbox" checked={reqIds.has(r.id)} onChange={(e) => setReqIds((cur) => {
                  const next = new Set(cur);
                  if (e.target.checked) next.add(r.id);
                  else next.delete(r.id);
                  return next;
                })} />
                <span className="font-mono text-xs">{r.key}</span>
                <span className="truncate">{r.current.title}</span>
              </label>
            ))}
          </fieldset>
        </details>
      )}
      <details>
        <summary className="cursor-pointer text-sm font-medium">Preconditions and steps (optional)</summary>
        <div className="mt-2 grid gap-3">
          <Field label="Preconditions" htmlFor="tc-pre">
            <Textarea id="tc-pre" rows={2} value={v.preconditions} onChange={set("preconditions")} />
          </Field>
          <Field label="Steps" htmlFor="tc-steps" hint="One per line.">
            <Textarea id="tc-steps" rows={4} value={v.steps} onChange={set("steps")} />
          </Field>
        </div>
      </details>
      <div className="flex justify-end gap-2">
        <Button type="button" variant="outline" onClick={onCancel}>
          Cancel
        </Button>
        <Button type="submit" loading={saving}>
          {submitLabel}
        </Button>
      </div>
    </form>
  );
}
