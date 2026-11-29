"use client";

import { Frame } from "lucide-react";

import { ProjectPicker } from "@/components/qa/project-picker";

export default function Page() {
  return (
    <ProjectPicker
      title="Figma Analyzer"
      description="Import Figma frames or upload screenshots, then review the AI's screen and component analysis."
      icon={Frame}
      segment="designs"
    />
  );
}
