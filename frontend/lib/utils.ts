import { clsx, type ClassValue } from "clsx";
import { twMerge } from "tailwind-merge";

import type {
  Basis,
  BugPriority,
  ComponentType,
  DocumentKind,
  EvidenceRef,
  GapCategory,
  GapStatus,
  ScreenStatus,
  Severity,
  TestType,
  Platform,
  Priority,
  ProcessingStatus,
  RequirementStatus,
  RequirementType,
  RoleKey,
} from "./types";

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs));
}

export const ROLE_LABELS: Record<RoleKey, string> = {
  owner: "Owner",
  admin: "Admin",
  qa_engineer: "QA Engineer",
  viewer: "Viewer",
};

export const ROLE_RANK: Record<RoleKey, number> = { viewer: 10, qa_engineer: 20, admin: 30, owner: 40 };

export function hasRole(role: RoleKey | undefined, min: RoleKey): boolean {
  return !!role && ROLE_RANK[role] >= ROLE_RANK[min];
}

export const PLATFORM_LABELS: Record<Platform, string> = {
  web: "Web application",
  android: "Android application",
  ios: "iOS application",
  api: "API / backend",
  multi_platform: "Multi-platform",
};

export const KIND_LABELS: Record<DocumentKind, string> = {
  requirement: "Requirement",
  design: "Design",
  business_logic: "Business logic",
  api_spec: "API documentation",
  test_cases: "Existing test cases",
  screenshot: "Screenshot",
  other: "Other",
};

export const PROCESSING_LABELS: Record<ProcessingStatus, string> = {
  queued: "Queued",
  processing: "Processing",
  processed: "Indexed",
  stored: "No text found",
  failed: "Failed",
};

export const ACCEPTED_EXTENSIONS = [".pdf", ".docx", ".xlsx", ".csv", ".txt", ".md", ".json", ".png", ".jpg", ".jpeg", ".webp"];

export function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  const units = ["KB", "MB", "GB"];
  let value = bytes / 1024;
  let unit = 0;
  while (value >= 1024 && unit < units.length - 1) {
    value /= 1024;
    unit += 1;
  }
  return `${value < 10 ? value.toFixed(1) : Math.round(value)} ${units[unit]}`;
}

export function formatDate(iso: string): string {
  return new Date(iso).toLocaleDateString(undefined, { year: "numeric", month: "short", day: "numeric" });
}

export function formatDateTime(iso: string): string {
  return new Date(iso).toLocaleString(undefined, {
    year: "numeric",
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

export function timeAgo(iso: string, now: number = Date.now()): string {
  const seconds = Math.max(0, Math.round((now - new Date(iso).getTime()) / 1000));
  if (seconds < 45) return "just now";
  const minutes = Math.round(seconds / 60);
  if (minutes < 60) return `${minutes} min ago`;
  const hours = Math.round(minutes / 60);
  if (hours < 24) return `${hours} h ago`;
  const days = Math.round(hours / 24);
  if (days < 30) return `${days} d ago`;
  return formatDate(iso);
}

export function parseTechStack(value: string): string[] {
  const seen = new Set<string>();
  const out: string[] = [];
  for (const raw of value.split(",")) {
    const item = raw.trim();
    if (item && !seen.has(item.toLowerCase())) {
      seen.add(item.toLowerCase());
      out.push(item);
    }
  }
  return out;
}

export function fileExtension(name: string): string {
  const dot = name.lastIndexOf(".");
  return dot >= 0 ? name.slice(dot).toLowerCase() : "";
}

export const REQUIREMENT_TYPE_LABELS: Record<RequirementType, string> = {
  functional: "Functional",
  non_functional: "Non-functional",
  business_rule: "Business rule",
  user_role: "User role",
  permission: "Permission",
  validation: "Validation",
  dependency: "Dependency",
  workflow: "Workflow",
  acceptance_criteria: "Acceptance criteria",
  constraint: "Constraint",
};

export const PRIORITY_LABELS: Record<Priority, string> = {
  critical: "Critical",
  high: "High",
  medium: "Medium",
  low: "Low",
};

export const REQUIREMENT_STATUS_LABELS: Record<RequirementStatus, string> = {
  draft: "Draft",
  approved: "Approved",
  rejected: "Rejected",
};

/** One acceptance criterion per non-empty line. */
export function parseLines(value: string): string[] {
  return value
    .split("\n")
    .map((l) => l.replace(/^\s*[-*•]\s*/, "").trim())
    .filter(Boolean);
}

export function sourceLocation(ref: { page: number | null; sheet: string | null }): string {
  if (ref.page) return `page ${ref.page}`;
  if (ref.sheet) return `sheet ${ref.sheet}`;
  return "";
}

// ---- Phase 3 labels ----------------------------------------------------------------------------

const titleCase = (v: string) => v[0].toUpperCase() + v.slice(1).replaceAll("_", " ");

export const COMPONENT_TYPES: ComponentType[] = [
  "input", "button", "dropdown", "date_picker", "checkbox", "radio", "toggle", "table", "list", "card", "modal",
  "bottom_sheet", "navigation", "tab", "text", "image", "link", "other",
];

export const BASIS_LABELS: Record<Basis, string> = {
  observed: "Observed",
  inferred: "Inferred",
  unknown: "Unknown",
};

export const SCREEN_STATUS_LABELS: Record<ScreenStatus, string> = {
  pending: "Not analysed",
  analyzing: "Analysing",
  draft: "Draft",
  approved: "Approved",
  failed: "Failed",
};

export const GAP_STATUS_LABELS: Record<GapStatus, string> = {
  open: "Open",
  under_review: "Under review",
  accepted: "Accepted",
  rejected: "Rejected",
  resolved: "Resolved",
};

const GAP_CATEGORIES: GapCategory[] = [
  "missing_requirement", "missing_validation", "missing_ui_state", "missing_error_handling",
  "inconsistent_requirement", "conflicting_rule", "missing_edge_case", "cross_module_impact", "security_permission",
  "workflow_gap", "data_consistency",
];
export const GAP_CATEGORY_LABELS = Object.fromEntries(GAP_CATEGORIES.map((c) => [c, titleCase(c)])) as Record<
  GapCategory,
  string
>;

const TEST_TYPES: TestType[] = [
  "positive", "negative", "boundary", "equivalence", "edge_case", "ui", "functional", "api", "integration",
  "regression", "permission", "cross_module",
];
export const TEST_TYPE_LABELS = Object.fromEntries(
  TEST_TYPES.map((t) => [t, t === "ui" ? "UI" : t === "api" ? "API" : titleCase(t)]),
) as Record<TestType, string>;

export const SEVERITY_LABELS: Record<Severity, string> = {
  blocker: "Blocker",
  critical: "Critical",
  major: "Major",
  minor: "Minor",
  trivial: "Trivial",
};

export const BUG_PRIORITIES: BugPriority[] = ["P0", "P1", "P2", "P3"];

export const BUG_FIELD_LABELS: Record<string, string> = {
  steps: "Steps to reproduce",
  preconditions: "Preconditions",
  environment: "Environment",
  expected_result: "Expected result",
  actual_result: "Actual result",
  severity: "Severity",
  priority: "Priority",
};

/** Short "where it came from" text for a cited source. */
export function evidenceLabel(ref: EvidenceRef): string {
  if (ref.type === "requirement" || ref.type === "gap") return ref.key ?? ref.type;
  if (ref.type === "design") return `${ref.screen} › ${ref.component}`;
  const where = sourceLocation({ page: ref.page ?? null, sheet: ref.sheet ?? null });
  return `${ref.document_title}${where ? `, ${where}` : ""}`;
}
