// Types mirroring the backend API (see /api/openapi.json).

export type RoleKey = "owner" | "admin" | "qa_engineer" | "viewer";
export type Platform = "web" | "android" | "ios" | "api" | "multi_platform";
export type ProjectStatus = "active" | "archived";
export type DocumentKind =
  | "requirement"
  | "design"
  | "business_logic"
  | "api_spec"
  | "test_cases"
  | "screenshot"
  | "other";
export type ProcessingStatus = "queued" | "processing" | "processed" | "stored" | "failed";
export type JobStatus = "queued" | "running" | "succeeded" | "failed" | "cancelled";

export interface PageMeta {
  cursor: string | null;
  next_cursor: string | null;
  limit: number;
}

export interface Envelope<T> {
  data: T;
  meta: { request_id: string | null; page: PageMeta | null };
}

export interface User {
  id: string;
  email: string;
  name: string;
  is_superadmin: boolean;
  created_at: string;
}

export interface Membership {
  project_id: string;
  project_name: string;
  project_status: ProjectStatus;
  role: RoleKey;
}

export interface Me {
  user: User;
  memberships: Membership[];
}

export interface TokenResponse {
  access_token: string;
  token_type: "bearer";
  expires_in: number;
  user: User;
}

export interface Project {
  id: string;
  name: string;
  description: string;
  project_type: string;
  application_url: string | null;
  platform: Platform;
  business_domain: string;
  tech_stack: string[];
  status: ProjectStatus;
  archived_at: string | null;
  version: number;
  created_by: string;
  created_at: string;
  updated_at: string;
  my_role: RoleKey;
  stats: { members: number; modules: number; documents: number };
}

export interface ProjectInput {
  name: string;
  platform: Platform;
  description?: string;
  project_type?: string;
  application_url?: string | null;
  business_domain?: string;
  tech_stack?: string[];
}

export interface Member {
  user_id: string;
  email: string;
  name: string;
  role: RoleKey;
  added_at: string;
}

export interface Role {
  key: RoleKey;
  name: string;
  rank: number;
  description: string;
}

export interface Module {
  id: string;
  project_id: string;
  name: string;
  description: string;
  version: number;
  created_at: string;
  updated_at: string;
  connected_module_ids: string[];
}

export interface DocumentVersion {
  id: string;
  version: number;
  filename: string;
  content_type: string;
  size_bytes: number;
  sha256: string;
  processing_status: ProcessingStatus;
  processing_error: string | null;
  uploaded_by: string;
  created_at: string;
}

export interface ProjectDocument {
  id: string;
  project_id: string;
  title: string;
  kind: DocumentKind;
  module_id: string | null;
  created_by: string;
  created_at: string;
  updated_at: string;
  current_version: DocumentVersion | null;
  version_count: number;
}

export interface DocumentDetail extends ProjectDocument {
  versions: DocumentVersion[];
  index: DocumentIndex | null;
}

export interface Extraction {
  id: string;
  document_version_id: string;
  extractor: string;
  text: string;
  char_count: number;
  meta: Record<string, unknown>;
  created_at: string;
}

export interface Job {
  id: string;
  project_id: string | null;
  kind: string;
  status: JobStatus;
  progress: number;
  stage: string | null;
  result: Record<string, unknown> | null;
  error: string | null;
  attempts: number;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
}

export interface Activity {
  id: string;
  project_id: string | null;
  actor_id: string | null;
  actor_name: string | null;
  action: string;
  entity_type: string;
  entity_id: string | null;
  summary: string;
  before: Record<string, unknown> | null;
  after: Record<string, unknown> | null;
  created_at: string;
}

export interface Dashboard {
  totals: {
    projects: number;
    active_projects: number;
    archived_projects: number;
    documents: number;
    modules: number;
    requirements: number;
    approved_requirements: number;
    test_cases: number;
    approved_test_cases: number;
    gaps: number;
    open_gaps: number;
    bug_reports: number;
    automation_runs: number;
    passed_runs: number;
    failed_runs: number;
  };
  recent_activity: Activity[];
  recent_jobs: Job[];
}

// ---- Phase 2: context engine and requirements -------------------------------------------------

export type RequirementType =
  | "functional"
  | "non_functional"
  | "business_rule"
  | "user_role"
  | "permission"
  | "validation"
  | "dependency"
  | "workflow"
  | "acceptance_criteria"
  | "constraint";
export type Priority = "critical" | "high" | "medium" | "low";
export type RequirementStatus = "draft" | "approved" | "rejected";

export interface SourceRef {
  document_id: string;
  document_version_id: string;
  document_title: string;
  chunk_id: string | null;
  page: number | null;
  sheet: string | null;
  char_start: number;
  char_end: number;
  quote: string;
}

export interface RequirementVersion {
  id: string;
  version: number;
  type: RequirementType;
  title: string;
  description: string;
  module_id: string | null;
  feature: string | null;
  user_role: string | null;
  priority: Priority;
  acceptance_criteria: string[];
  source_refs: SourceRef[];
  origin: "ai" | "manual" | "edit";
  confidence: "high" | "medium" | "low" | null;
  change_reason: string | null;
  created_by: string;
  created_at: string;
}

export interface Requirement {
  id: string;
  project_id: string;
  key: string;
  status: RequirementStatus;
  current_version_no: number;
  approved_version_no: number | null;
  possible_duplicate_of: string | null;
  possible_duplicate_key: string | null;
  rejection_reason: string | null;
  reviewed_at: string | null;
  created_at: string;
  updated_at: string;
  current: RequirementVersion;
}

export interface RequirementDetail extends Requirement {
  versions: RequirementVersion[];
}

export interface RequirementInput {
  type: RequirementType;
  title: string;
  description: string;
  module_id: string | null;
  feature: string | null;
  user_role: string | null;
  priority: Priority;
  acceptance_criteria: string[];
}

export interface RequirementDiff {
  from_version: number;
  to_version: number;
  changes: { field: string; before: unknown; after: unknown }[];
  description_diff: string[];
}

export interface ContextHit {
  chunk_id: string;
  document_id: string;
  document_version_id: string;
  document_title: string;
  document_version: number;
  module_id: string | null;
  page: number | null;
  sheet: string | null;
  char_start: number;
  char_end: number;
  content: string;
  score: number;
  similarity: number | null;
  lexical_rank: number | null;
}

export interface AIStatus {
  llm: { configured: boolean; provider: string; model: string; source?: "settings" | "environment" | "personal" };
  embeddings: { provider: string; model: string; dimensions: number };
  ocr: { available: boolean; languages: string };
  sandbox: { configured: boolean; engine: string; image: string };
}

export type LLMProviderName = "none" | "anthropic" | "openai" | "ollama";

export interface LLMSettings {
  source: "settings" | "environment";
  provider: LLMProviderName;
  model: string;
  auth_mode: "api_key" | "account";
  key_set: boolean;
  key_hint: string;
  base_url: string | null;
  effort: string;
  updated_at: string | null;
  updated_by: string | null;
}

export interface PersonalKey {
  key_set: boolean;
  key_hint: string;
  updated_at: string | null;
}

export interface ConnectorToken {
  id: string;
  name: string;
  prefix: string;
  created_at: string;
  last_used_at: string | null;
  revoked_at: string | null;
  token?: string;
}

export interface LLMTest {
  ok: boolean;
  provider: string;
  model: string;
  latency_ms: number;
  message: string;
}

export interface DocumentIndex {
  chunk_count: number;
  char_count: number;
  warnings: string[];
  ocr_pages: number[];
  pages: number | null;
}

export interface ExtractionResult {
  created: number;
  keys: string[];
  discarded_uncited: number;
  dropped_citations: number;
  merged_duplicates: number;
  possible_duplicates: number;
  open_questions: string[];
  model_calls: number;
  windows: number;
}

// ---- Phase 3: designs, gaps, test cases, bug reports ------------------------------------------

export type Basis = "observed" | "inferred" | "unknown";
export type StateShown = "shown" | "not_shown" | "unknown";
export type ScreenStatus = "pending" | "analyzing" | "draft" | "approved" | "failed";
export type ComponentType = "input" | "button" | "dropdown" | "date_picker" | "checkbox" | "radio" | "toggle" | "table" | "list" | "card" | "modal" | "bottom_sheet" | "navigation" | "tab" | "text" | "image" | "link" | "other";

export interface FigmaFrame {
  node_id: string;
  name: string;
  page: string;
}

export interface FigmaFile {
  id: string;
  file_key: string;
  name: string;
  last_modified: string | null;
  frames: FigmaFrame[];
}

export interface FigmaStatus {
  connected: boolean;
  handle: string | null;
  connected_at: string | null;
  files: FigmaFile[];
}

export interface DesignComponent {
  id?: string;
  name: string;
  type: ComponentType;
  basis: Basis;
  expected_behavior: string;
  user_actions: string[];
  validations: string[];
  edge_cases: string[];
  missing_information: string[];
}

export interface DesignScreen {
  id: string;
  project_id: string;
  module_id: string | null;
  source: "upload" | "figma";
  figma_node_id: string | null;
  name: string;
  position: number;
  filename: string | null;
  status: ScreenStatus;
  summary: string;
  /** Empty until the screen is analysed. */
  states: { loading: StateShown; empty: StateShown; error: StateShown } | Record<string, never>;
  flows: string[];
  open_questions: string[];
  error: string | null;
  version: number;
  approved_at: string | null;
  created_at: string;
  updated_at: string;
  component_count: number;
  unknown_count: number;
}

export interface DesignScreenDetail extends DesignScreen {
  components: DesignComponent[];
}

/** Where an AI statement came from; always carries the verified quote. */
export interface EvidenceRef {
  type: "requirement" | "design" | "gap" | "document";
  quote: string;
  key?: string;
  requirement_id?: string;
  screen?: string;
  component?: string;
  document_title?: string;
  page?: number | null;
  sheet?: string | null;
}

export type GapStatus = "open" | "under_review" | "accepted" | "rejected" | "resolved";
export type GapCategory = "missing_requirement" | "missing_validation" | "missing_ui_state" | "missing_error_handling" | "inconsistent_requirement" | "conflicting_rule" | "missing_edge_case" | "cross_module_impact" | "security_permission" | "workflow_gap" | "data_consistency";

export interface Gap {
  id: string;
  key: string;
  analysis_id: string | null;
  module_id: string | null;
  feature: string | null;
  category: GapCategory;
  title: string;
  description: string;
  impact: string;
  suggestion: string;
  priority: Priority;
  confidence: "high" | "medium" | "low" | null;
  basis: "confirmed" | "assumption";
  evidence: EvidenceRef[];
  status: GapStatus;
  resolution_note: string | null;
  possible_duplicate_key: string | null;
  version: number;
  created_at: string;
  updated_at: string;
}

export interface GapRunResult {
  created: number;
  discarded_unevidenced: number;
  merged_duplicates: number;
  possible_duplicates: number;
  model_calls: number;
}

export type TestType = "positive" | "negative" | "boundary" | "equivalence" | "edge_case" | "ui" | "functional" | "api" | "integration" | "regression" | "permission" | "cross_module";
export type TestCaseStatus = "draft" | "approved" | "rejected";

export interface TestCaseVersion {
  id: string;
  version: number;
  module_id: string | null;
  title: string;
  expected_result: string;
  test_type: TestType;
  priority: Priority;
  user_role: string | null;
  preconditions: string;
  steps: string[];
  source_refs: EvidenceRef[];
  origin: "ai" | "manual" | "edit";
  confidence: "high" | "medium" | "low" | null;
  change_reason: string | null;
  created_at: string;
}

export interface TestCase {
  id: string;
  key: string;
  suite_id: string | null;
  status: TestCaseStatus;
  current_version_no: number;
  approved_version_no: number | null;
  possible_duplicate_key: string | null;
  rejection_reason: string | null;
  created_at: string;
  updated_at: string;
  current: TestCaseVersion;
}

export interface TestCaseDetail extends TestCase {
  versions: TestCaseVersion[];
}

export interface TestSuite {
  id: string;
  name: string;
  description: string;
}

export interface TestCaseInput {
  requirement_ids: string[];
  title: string;
  expected_result: string;
  module_id: string | null;
  test_type: TestType;
  priority: Priority;
  user_role: string | null;
  preconditions: string;
  steps: string[];
}

export interface GenerationResult {
  created: number;
  discarded_uncited: number;
  discarded_format: number;
  discarded_unanchored: number;
  merged_duplicates: number;
  possible_duplicates: number;
}

export type BugStyle = "professional" | "bug_report";
export type Severity = "blocker" | "critical" | "major" | "minor" | "trivial";
export type BugPriority = "P0" | "P1" | "P2" | "P3";

export interface BugLine {
  text: string;
  basis: "reported" | "inferred";
}

export interface BugReport {
  id: string;
  key: string;
  status: "generating" | "draft" | "final" | "failed";
  style: BugStyle;
  title: string;
  module_id: string | null;
  platform: string | null;
  device: string | null;
  reported_actual: string;
  reported_notes: string;
  description: string;
  environment: string;
  preconditions: BugLine[];
  steps: BugLine[];
  expected_result: string;
  actual_result: string;
  severity: Severity | null;
  priority: BugPriority | null;
  suggested_root_cause: string | null;
  needs_confirmation: string[];
  source_refs: EvidenceRef[];
  error: string | null;
  version: number;
  job_id: string | null;
  created_at: string;
  updated_at: string;
  attachments: { id: string; filename: string; content_type: string; size_bytes: number }[];
}

// ---- Phase 4: automation ----------------------------------------------------------------------

export interface TestEnvironment {
  id: string;
  name: string;
  base_url: string;
  allowed_hosts: string[];
  secret_names: string[];
  capture: { screenshot: string; trace: string; video: string };
  authorized: boolean;
  authorized_at: string | null;
  version: number;
  updated_at: string;
}

export interface ScriptFile {
  path: string;
  content: string;
}

export interface Violation {
  path: string;
  line: number;
  rule: string;
  message: string;
}

export interface LocatorAdvice {
  file: string;
  current: string;
  suggested: string;
  reason: string;
}

export interface ScriptExplanation {
  summary: string;
  tests: { title: string; what_it_checks: string; steps: string[] }[];
  risks: string[];
  locator_improvements: LocatorAdvice[];
  fixture_suggestions: string[];
}

export interface ScriptVersion {
  id: string;
  version: number;
  violations: Violation[];
  assumptions: string[];
  explanation: ScriptExplanation | null;
  origin: "ai" | "manual" | "edit";
  change_reason: string | null;
  created_at: string;
  files?: ScriptFile[];
}

export interface AutomationScript {
  id: string;
  key: string;
  name: string;
  status: "draft" | "approved" | "rejected";
  current_version_no: number;
  approved_version_no: number | null;
  test_cases: { id: string; key: string }[];
  uncovered: string[];
  violation_count: number;
  rejection_reason: string | null;
  created_at: string;
  updated_at: string;
}

export interface ScriptDetail extends AutomationScript {
  current: ScriptVersion & { files: ScriptFile[] };
  versions: ScriptVersion[];
  tests: { file: string; title: string }[];
}

export type RunStatus = "queued" | "running" | "passed" | "failed" | "error" | "cancelled";

export interface Artifact {
  id: string;
  kind: string;
  name: string;
  content_type: string;
  size_bytes: number;
}

export interface FailureAnalysis {
  category: "app_defect" | "script_defect" | "locator" | "test_data" | "environment" | "timing" | "unknown";
  summary: string;
  explanation: string;
  evidence: { source: "error" | "snapshot" | "code"; quote: string }[];
  dropped_evidence: number;
  suggested_fix: string;
  code_change: { file: string; before: string; after: string } | null;
  locator_suggestions: LocatorAdvice[];
  likely_app_bug: boolean;
  confidence: "high" | "medium" | "low";
}

export interface RunResult {
  id: string;
  title: string;
  file: string;
  status: "passed" | "failed" | "timedOut" | "skipped" | "interrupted" | "flaky";
  duration_ms: number;
  error_message: string | null;
  error_stack: string | null;
  artifacts: Artifact[];
  analysis: FailureAnalysis | null;
  bug_id: string | null;
  test_case_id: string | null;
  test_case_key: string | null;
}

export interface AutomationRun {
  id: string;
  key: string;
  status: RunStatus;
  source: "sandbox" | "ci";
  ci_url: string | null;
  commit_sha: string | null;
  totals: { passed?: number; failed?: number; skipped?: number; flaky?: number };
  duration_ms: number | null;
  exit_code: number | null;
  error: string | null;
  job_id: string | null;
  started_at: string | null;
  finished_at: string | null;
  created_at: string;
  script: { id: string; key: string; name: string; version: number | null };
  environment: { id: string; name: string; base_url: string };
}

export interface RunDetail extends AutomationRun {
  log: string;
  results: RunResult[];
}

export interface ExploreFinding {
  page: string;
  element: string;
  locator: string;
  note: string;
}

export interface ExploreAction {
  id: string;
  seq: number;
  tool: string;
  arguments: Record<string, unknown>;
  reason: string;
  needs_approval: boolean;
  status: "executed" | "failed" | "pending" | "approved" | "rejected" | "blocked" | "expired";
  result: string;
  decided_at: string | null;
  created_at: string;
}

export interface ExploreSession {
  id: string;
  environment_id: string;
  environment_name: string;
  start_url: string;
  goal: string;
  status: "queued" | "running" | "awaiting_approval" | "completed" | "failed" | "cancelled";
  steps: number;
  summary: string;
  findings: ExploreFinding[];
  error: string | null;
  created_at: string;
  updated_at: string;
  actions?: ExploreAction[];
}

// ---- Phase 5: traceability, impact, analytics, collaboration, GitHub ---------------------------

export interface TraceRow {
  id: string;
  key: string;
  title: string;
  status: RequirementStatus;
  module_id: string | null;
  version: number;
  designs: { screen_id: string; screen: string; component: string }[];
  gaps: { id: string; key: string; title: string; status: GapStatus; priority: Priority }[];
  test_cases: { id: string; key: string; title: string; status: TestCaseStatus; cited_version: number; outdated: boolean }[];
  approved_test_cases: number;
  outdated_test_cases: number;
  bugs: { id: string; key: string; title: string; status: string; severity: Severity | null }[];
  scripts: { id: string; key: string; name: string; status: string; last_run: { key: string; status: RunStatus; at: string } | null }[];
}

export interface TraceMatrix {
  rows: TraceRow[];
  summary: { requirements: number; approved: number; covered: number; with_outdated_tests: number; automated: number };
}

export interface ImpactSuggestion {
  id: string;
  kind: "review" | "update" | "new";
  test_case_id?: string;
  key?: string;
  title: string;
  expected_result?: string;
  steps?: string[];
  test_type?: string;
  priority?: Priority;
  reason: string;
  decision: string | null;
  created_key?: string;
}

export interface ImpactAnalysis {
  id: string;
  requirement_id: string;
  requirement_key: string;
  from_version: number;
  to_version: number;
  status: "ready" | "suggesting" | "failed" | "closed";
  impact: {
    changes: { field: string; before: unknown; after: unknown }[];
    description_diff: string[];
    modules: { id: string; name: string; relation: "direct" | "connected" }[];
    test_cases: TraceRow["test_cases"];
    scripts: TraceRow["scripts"];
    gaps: TraceRow["gaps"];
    bugs: TraceRow["bugs"];
    summary?: string;
  };
  suggestions: ImpactSuggestion[];
  job_id: string | null;
  error: string | null;
  created_at: string;
}

export interface Analytics {
  range: { from: string; to: string };
  totals: {
    requirements: number;
    approved_requirements: number;
    gaps: number;
    open_gaps: number;
    test_cases: number;
    approved_test_cases: number;
    coverage_pct: number | null;
    covered_requirements: number;
    bug_reports: number;
    automation_runs: number;
    pass_rate_pct: number | null;
  };
  bug_severity: { severity: string; count: number }[];
  gap_priority: { priority: Priority; total: number; open: number }[];
  module_coverage: { module_id: string; module: string; approved_requirements: number; covered_requirements: number; test_cases: number }[];
  execution_trend: { date: string; passed: number; failed: number; error: number }[];
}

export type EntityType = "requirement" | "gap" | "test_case" | "bug_report" | "automation_script" | "design_screen";

export interface CommentItem {
  id: string;
  author_id: string;
  author_name: string;
  body: string;
  mentions: string[];
  created_at: string;
  edited_at: string | null;
}

export interface Thread {
  comments: CommentItem[];
  assignee: { id: string; name: string } | null;
}

export interface NotificationItem {
  id: string;
  project_id: string;
  kind: "mention" | "assignment" | "comment";
  entity_type: EntityType;
  entity_id: string;
  summary: string;
  read_at: string | null;
  created_at: string;
}

export interface GitHubStatus {
  connected: boolean;
  repository?: string;
  base_branch?: string;
  path?: string;
  login?: string | null;
}

export interface CIToken {
  id: string;
  name: string;
  prefix: string;
  created_at: string;
  last_used_at: string | null;
  revoked_at: string | null;
  token?: string;
}
