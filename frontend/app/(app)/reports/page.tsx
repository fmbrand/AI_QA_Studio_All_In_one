"use client";

import { PieChart } from "lucide-react";

import { ProjectPicker } from "@/components/qa/project-picker";

export default function Page() {
  return (
    <ProjectPicker
      title="QA Reports"
      description="Coverage, gaps, bugs and automation results for a project, filtered by module, date range and status."
      icon={PieChart}
      segment="reports"
    />
  );
}
