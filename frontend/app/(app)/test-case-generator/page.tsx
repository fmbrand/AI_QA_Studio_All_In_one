"use client";

import { ListChecks } from "lucide-react";

import { ProjectPicker } from "@/components/qa/project-picker";

export default function Page() {
  return (
    <ProjectPicker
      title="Test Case Generator"
      description="Generate “Verify that …” test cases from approved requirements and designs, review them and export."
      icon={ListChecks}
      segment="test-cases"
    />
  );
}
