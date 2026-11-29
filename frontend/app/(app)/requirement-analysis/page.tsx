"use client";

import { FileSearch } from "lucide-react";

import { ProjectPicker } from "@/components/qa/project-picker";

export default function Page() {
  return (
    <ProjectPicker
      title="Requirement Analysis"
      description="Extract requirements from a project's documents, review them, and keep their version history."
      icon={FileSearch}
      segment="requirements"
    />
  );
}
