"use client";

import { Bot } from "lucide-react";

import { ProjectPicker } from "@/components/qa/project-picker";

export default function Page() {
  return (
    <ProjectPicker
      title="Automation Center"
      description="Generate Playwright scripts from approved test cases, review them, run them in a sandbox and analyse failures."
      icon={Bot}
      segment="automation"
    />
  );
}
