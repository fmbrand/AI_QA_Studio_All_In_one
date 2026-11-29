"use client";

import { Bug } from "lucide-react";

import { ProjectPicker } from "@/components/qa/project-picker";

export default function Page() {
  return (
    <ProjectPicker
      title="Bug Report Generator"
      description="Turn a bug title and evidence into a complete report, with unknown fields marked for confirmation."
      icon={Bug}
      segment="bugs"
    />
  );
}
