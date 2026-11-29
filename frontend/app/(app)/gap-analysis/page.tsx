"use client";

import { ClipboardCheck } from "lucide-react";

import { ProjectPicker } from "@/components/qa/project-picker";

export default function Page() {
  return (
    <ProjectPicker
      title="Gap Analysis"
      description="Find missing requirements, validations, states and conflicts, each backed by evidence."
      icon={ClipboardCheck}
      segment="gaps"
    />
  );
}
