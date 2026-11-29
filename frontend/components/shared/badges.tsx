import { Badge, type BadgeProps } from "@/components/ui/badge";
import type {
  Basis,
  BugReport,
  GapStatus,
  JobStatus,
  Priority,
  ProcessingStatus,
  ProjectStatus,
  RequirementStatus,
  RoleKey,
  ScreenStatus,
  Severity,
} from "@/lib/types";
import {
  BASIS_LABELS,
  GAP_STATUS_LABELS,
  PRIORITY_LABELS,
  PROCESSING_LABELS,
  REQUIREMENT_STATUS_LABELS,
  ROLE_LABELS,
  SCREEN_STATUS_LABELS,
  SEVERITY_LABELS,
} from "@/lib/utils";

const PROCESSING_VARIANT: Record<ProcessingStatus, BadgeProps["variant"]> = {
  queued: "outline",
  processing: "primary",
  processed: "success",
  stored: "default",
  failed: "destructive",
};

export function ProcessingBadge({ status }: { status: ProcessingStatus }) {
  return <Badge variant={PROCESSING_VARIANT[status]}>{PROCESSING_LABELS[status]}</Badge>;
}

const JOB_VARIANT: Record<JobStatus, BadgeProps["variant"]> = {
  queued: "outline",
  running: "primary",
  succeeded: "success",
  failed: "destructive",
  cancelled: "default",
};

export function JobStatusBadge({ status }: { status: JobStatus }) {
  return <Badge variant={JOB_VARIANT[status]}>{status[0].toUpperCase() + status.slice(1)}</Badge>;
}

export function ProjectStatusBadge({ status }: { status: ProjectStatus }) {
  return status === "archived" ? <Badge variant="warning">Archived</Badge> : <Badge variant="success">Active</Badge>;
}

export function RoleBadge({ role }: { role: RoleKey }) {
  return <Badge variant={role === "owner" || role === "admin" ? "primary" : "default"}>{ROLE_LABELS[role]}</Badge>;
}

const REQ_STATUS_VARIANT: Record<RequirementStatus, BadgeProps["variant"]> = {
  draft: "outline",
  approved: "success",
  rejected: "destructive",
};

export function RequirementStatusBadge({ status }: { status: RequirementStatus }) {
  return <Badge variant={REQ_STATUS_VARIANT[status]}>{REQUIREMENT_STATUS_LABELS[status]}</Badge>;
}

const PRIORITY_VARIANT: Record<Priority, BadgeProps["variant"]> = {
  critical: "destructive",
  high: "warning",
  medium: "default",
  low: "outline",
};

export function PriorityBadge({ priority }: { priority: Priority }) {
  return <Badge variant={PRIORITY_VARIANT[priority]}>{PRIORITY_LABELS[priority]}</Badge>;
}

export function OriginBadge({ origin, confidence }: { origin: string; confidence: string | null }) {
  if (origin !== "ai") return <Badge variant="outline">{origin === "manual" ? "Manual" : "Edited"}</Badge>;
  return (
    <Badge variant="primary" title="Extracted by AI; review before approving">
      AI{confidence ? ` · ${confidence} confidence` : ""}
    </Badge>
  );
}

const SCREEN_VARIANT: Record<ScreenStatus, BadgeProps["variant"]> = {
  pending: "outline",
  analyzing: "primary",
  draft: "default",
  approved: "success",
  failed: "destructive",
};

export function ScreenStatusBadge({ status }: { status: ScreenStatus }) {
  return <Badge variant={SCREEN_VARIANT[status]}>{SCREEN_STATUS_LABELS[status]}</Badge>;
}

const BASIS_VARIANT: Record<Basis, BadgeProps["variant"]> = { observed: "success", inferred: "warning", unknown: "outline" };
const BASIS_HINT: Record<Basis, string> = {
  observed: "Visible in the design",
  inferred: "Not visible; the AI assumed it",
  unknown: "The design does not show this",
};

export function BasisBadge({ basis }: { basis: Basis }) {
  return (
    <Badge variant={BASIS_VARIANT[basis]} title={BASIS_HINT[basis]}>
      {BASIS_LABELS[basis]}
    </Badge>
  );
}

const GAP_VARIANT: Record<GapStatus, BadgeProps["variant"]> = {
  open: "outline",
  under_review: "primary",
  accepted: "warning",
  rejected: "default",
  resolved: "success",
};

export function GapStatusBadge({ status }: { status: GapStatus }) {
  return <Badge variant={GAP_VARIANT[status]}>{GAP_STATUS_LABELS[status]}</Badge>;
}

export function ConfirmedBadge({ basis }: { basis: "confirmed" | "assumption" }) {
  return basis === "confirmed" ? (
    <Badge variant="success" title="Backed directly by the cited sources">Confirmed</Badge>
  ) : (
    <Badge variant="warning" title="The AI's reading of the sources; check it">Assumption</Badge>
  );
}

const SEVERITY_VARIANT: Record<Severity, BadgeProps["variant"]> = {
  blocker: "destructive",
  critical: "destructive",
  major: "warning",
  minor: "default",
  trivial: "outline",
};

export function SeverityBadge({ severity }: { severity: Severity | null }) {
  if (!severity) return <NeedsConfirmation />;
  return <Badge variant={SEVERITY_VARIANT[severity]}>{SEVERITY_LABELS[severity]}</Badge>;
}

export function NeedsConfirmation() {
  return (
    <Badge variant="warning" title="Not in the evidence you gave; confirm before sharing">
      Needs confirmation
    </Badge>
  );
}

const BUG_VARIANT: Record<BugReport["status"], BadgeProps["variant"]> = {
  generating: "primary",
  draft: "outline",
  final: "success",
  failed: "destructive",
};

export function BugStatusBadge({ status }: { status: BugReport["status"] }) {
  return <Badge variant={BUG_VARIANT[status]}>{status[0].toUpperCase() + status.slice(1)}</Badge>;
}
