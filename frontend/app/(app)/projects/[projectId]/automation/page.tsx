"use client";

import { useState } from "react";

import { EnvironmentsPanel } from "@/components/automation/environments-panel";
import { ExplorePanel } from "@/components/automation/explore-panel";
import { GitHubPanel } from "@/components/automation/github-panel";
import { RunsPanel } from "@/components/automation/runs-panel";
import { ScriptsPanel } from "@/components/automation/scripts-panel";
import { useCurrentProject } from "@/components/project/project-context";
import { useAIStatus } from "@/lib/queries";
import { cn } from "@/lib/utils";

const SECTIONS = [
  { id: "scripts", label: "Scripts" },
  { id: "runs", label: "Runs" },
  { id: "explore", label: "Explore" },
  { id: "environments", label: "Environments" },
  { id: "github", label: "GitHub & CI" },
] as const;
type Section = (typeof SECTIONS)[number]["id"];

export default function AutomationPage() {
  const { project, canEdit, canAdmin, archived } = useCurrentProject();
  const ai = useAIStatus();
  const [section, setSection] = useState<Section>("scripts");
  const [openRun, setOpenRun] = useState<string | null>(null);

  return (
    <>
      {ai.data && !ai.data.sandbox.configured && (
        <p className="mb-4 rounded-md border px-3 py-2 text-sm text-muted-foreground">
          Script execution and exploring are off: the server has no sandbox. An administrator sets{" "}
          <code className="font-mono">SANDBOX_ENGINE</code> (podman or docker) and builds the runner image. Scripts can
          still be written, generated, reviewed and downloaded.
        </p>
      )}
      <div className="mb-4 flex gap-1" role="tablist" aria-label="Automation sections">
        {SECTIONS.map((s) => (
          <button
            key={s.id}
            role="tab"
            aria-selected={section === s.id}
            onClick={() => setSection(s.id)}
            className={cn(
              "rounded-md px-3 py-1.5 text-sm",
              section === s.id ? "bg-primary/10 font-medium text-primary" : "text-muted-foreground hover:bg-accent",
            )}
          >
            {s.label}
          </button>
        ))}
      </div>
      {section === "scripts" && (
        <ScriptsPanel projectId={project.id} canEdit={canEdit} onRunStarted={(r) => {
          setOpenRun(r.id);
          setSection("runs");
        }} />
      )}
      {section === "runs" && <RunsPanel projectId={project.id} canEdit={canEdit} openRunId={openRun} onOpen={setOpenRun} />}
      {section === "explore" && <ExplorePanel projectId={project.id} canEdit={canEdit} />}
      {section === "environments" && <EnvironmentsPanel projectId={project.id} canAdmin={canAdmin && !archived} />}
      {section === "github" && <GitHubPanel projectId={project.id} canAdmin={canAdmin && !archived} />}
    </>
  );
}
