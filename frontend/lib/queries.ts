"use client";

import { useInfiniteQuery, useQuery } from "@tanstack/react-query";

import { api } from "./api";
import type {
  AIStatus,
  LLMSettings,
  PersonalKey,
  ConnectorToken,
  Activity,
  Analytics,
  CIToken,
  EntityType,
  GitHubStatus,
  ImpactAnalysis,
  NotificationItem,
  Thread,
  TraceMatrix,
  TraceRow,
  AutomationRun,
  AutomationScript,
  ExploreSession,
  RunDetail,
  ScriptDetail,
  TestEnvironment,
  BugReport,
  Dashboard,
  DesignScreen,
  DesignScreenDetail,
  FigmaStatus,
  Gap,
  DocumentDetail,
  Extraction,
  Job,
  Me,
  Member,
  Module,
  Project,
  ProjectDocument,
  ProjectStatus,
  Requirement,
  RequirementDetail,
  RequirementDiff,
  Role,
  TestCase,
  TestCaseDetail,
  TestSuite,
} from "./types";

export const keys = {
  me: ["me"] as const,
  dashboard: ["dashboard"] as const,
  roles: ["roles"] as const,
  projects: (status?: ProjectStatus, q?: string) => ["projects", { status, q }] as const,
  project: (id: string) => ["project", id] as const,
  members: (id: string) => ["project", id, "members"] as const,
  modules: (id: string) => ["project", id, "modules"] as const,
  documents: (id: string, filters: Record<string, string | undefined> = {}) =>
    ["project", id, "documents", filters] as const,
  document: (id: string, docId: string) => ["project", id, "document", docId] as const,
  extractions: (id: string, docId: string) => ["project", id, "document", docId, "extractions"] as const,
  activity: (id: string) => ["project", id, "activity"] as const,
  jobs: (id: string) => ["project", id, "jobs"] as const,
  job: (jobId: string) => ["job", jobId] as const,
  aiStatus: ["ai-status"] as const,
  llmSettings: ["admin", "llm"] as const,
  myAIKey: ["me", "ai-key"] as const,
  connectorTokens: ["me", "connector-tokens"] as const,
  requirements: (id: string, filters: Record<string, string | undefined> = {}) =>
    ["project", id, "requirements", filters] as const,
  requirement: (id: string, reqId: string) => ["project", id, "requirement", reqId] as const,
  requirementDiff: (id: string, reqId: string, a: number, b: number) =>
    ["project", id, "requirement", reqId, "diff", a, b] as const,
};

function qs(params: Record<string, string | undefined>): string {
  const search = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) if (v) search.set(k, v);
  const s = search.toString();
  return s ? `?${s}` : "";
}

export const useMe = () => useQuery({ queryKey: keys.me, queryFn: ({ signal }) => api.get<Me>("/me", signal) });

export const useDashboard = () =>
  useQuery({ queryKey: keys.dashboard, queryFn: ({ signal }) => api.get<Dashboard>("/dashboard", signal) });

export const useRoles = () =>
  useQuery({ queryKey: keys.roles, queryFn: () => api.get<Role[]>("/roles"), staleTime: Infinity });

export const useProjects = (status?: ProjectStatus, q?: string) =>
  useQuery({
    queryKey: keys.projects(status, q),
    queryFn: ({ signal }) => api.get<Project[]>(`/projects${qs({ status, q, limit: "200" })}`, signal),
  });

export const useProject = (id: string) =>
  useQuery({ queryKey: keys.project(id), queryFn: ({ signal }) => api.get<Project>(`/projects/${id}`, signal) });

export const useMembers = (id: string) =>
  useQuery({
    queryKey: keys.members(id),
    queryFn: ({ signal }) => api.get<Member[]>(`/projects/${id}/members`, signal),
  });

export const useModules = (id: string) =>
  useQuery({
    queryKey: keys.modules(id),
    queryFn: ({ signal }) => api.get<Module[]>(`/projects/${id}/modules`, signal),
  });

const isProcessing = (docs: ProjectDocument[] | undefined) =>
  !!docs?.some((d) => d.current_version && ["queued", "processing"].includes(d.current_version.processing_status));

export const useDocuments = (id: string, filters: { kind?: string; module_id?: string; q?: string } = {}) =>
  useQuery({
    queryKey: keys.documents(id, filters),
    queryFn: ({ signal }) =>
      api.get<ProjectDocument[]>(`/projects/${id}/documents${qs({ ...filters, limit: "200" })}`, signal),
    // Poll while the worker is still processing an upload.
    refetchInterval: (query) => (isProcessing(query.state.data) ? 2000 : false),
  });

export const useDocument = (id: string, docId: string | null) =>
  useQuery({
    queryKey: keys.document(id, docId ?? ""),
    queryFn: ({ signal }) => api.get<DocumentDetail>(`/projects/${id}/documents/${docId}`, signal),
    enabled: !!docId,
    refetchInterval: (query) => (isProcessing(query.state.data ? [query.state.data] : undefined) ? 2000 : false),
  });

export const useExtractions = (id: string, docId: string | null) =>
  useQuery({
    queryKey: keys.extractions(id, docId ?? ""),
    queryFn: ({ signal }) => api.get<Extraction[]>(`/projects/${id}/documents/${docId}/extractions`, signal),
    enabled: !!docId,
  });

export const useJobs = (id: string) =>
  useQuery({
    queryKey: keys.jobs(id),
    queryFn: ({ signal }) => api.get<Job[]>(`/projects/${id}/jobs`, signal),
    refetchInterval: (query) =>
      query.state.data?.some((j) => j.status === "queued" || j.status === "running") ? 2000 : false,
  });

export const useActivity = (id: string) =>
  useInfiniteQuery({
    queryKey: keys.activity(id),
    initialPageParam: undefined as string | undefined,
    queryFn: async ({ pageParam }) => api.page<Activity[]>(`/projects/${id}/activity${qs({ cursor: pageParam, limit: "30" })}`),
    getNextPageParam: (last) => last.meta.page?.next_cursor ?? undefined,
  });

export const useAIStatus = () =>
  useQuery({ queryKey: keys.aiStatus, queryFn: ({ signal }) => api.get<AIStatus>("/ai/status", signal), staleTime: 60_000 });

export const useLLMSettings = () =>
  useQuery({ queryKey: keys.llmSettings, queryFn: ({ signal }) => api.get<LLMSettings>("/admin/llm", signal) });

export const useMyAIKey = () =>
  useQuery({ queryKey: keys.myAIKey, queryFn: ({ signal }) => api.get<PersonalKey>("/me/ai-key", signal) });

export const useConnectorTokens = () =>
  useQuery({ queryKey: keys.connectorTokens, queryFn: ({ signal }) => api.get<ConnectorToken[]>("/me/connector-tokens", signal) });

/** Polls a job every 2 s until it finishes. */
export const useJob = (jobId: string | null) =>
  useQuery({
    queryKey: keys.job(jobId ?? ""),
    queryFn: ({ signal }) => api.get<Job>(`/jobs/${jobId}`, signal),
    enabled: !!jobId,
    refetchInterval: (query) =>
      query.state.data && ["succeeded", "failed", "cancelled"].includes(query.state.data.status) ? false : 2000,
  });

export interface RequirementFilters {
  status?: string;
  type?: string;
  priority?: string;
  module_id?: string;
  q?: string;
}

export const useRequirements = (id: string, filters: RequirementFilters = {}) =>
  useQuery({
    queryKey: keys.requirements(id, { ...filters }),
    queryFn: ({ signal }) =>
      api.get<Requirement[]>(`/projects/${id}/requirements${qs({ ...filters, limit: "200" })}`, signal),
  });

export const useRequirement = (id: string, reqId: string | null) =>
  useQuery({
    queryKey: keys.requirement(id, reqId ?? ""),
    queryFn: ({ signal }) => api.get<RequirementDetail>(`/projects/${id}/requirements/${reqId}`, signal),
    enabled: !!reqId,
  });

export const useRequirementDiff = (id: string, reqId: string, a: number | null, b: number | null) =>
  useQuery({
    queryKey: keys.requirementDiff(id, reqId, a ?? 0, b ?? 0),
    queryFn: ({ signal }) =>
      api.get<RequirementDiff>(`/projects/${id}/requirements/${reqId}/diff?from=${a}&to=${b}`, signal),
    enabled: a !== null && b !== null,
  });

// ---- Phase 3 ------------------------------------------------------------------------------------

type Filters = Record<string, string | undefined>;
const list = <T,>(path: string, filters: Filters) => api.get<T[]>(`${path}${qs({ ...filters, limit: "200" })}`);

export const useFigma = (id: string) =>
  useQuery({ queryKey: ["project", id, "figma"], queryFn: ({ signal }) => api.get<FigmaStatus>(`/projects/${id}/figma`, signal) });

export const useScreens = (id: string, filters: Filters = {}) =>
  useQuery({
    queryKey: ["project", id, "screens", filters],
    queryFn: () => api.get<DesignScreen[]>(`/projects/${id}/design-screens${qs(filters)}`),
    refetchInterval: (query) => (query.state.data?.some((s) => s.status === "analyzing") ? 2000 : false),
  });

export const useScreen = (id: string, screenId: string | null) =>
  useQuery({
    queryKey: ["project", id, "screen", screenId],
    queryFn: ({ signal }) => api.get<DesignScreenDetail>(`/projects/${id}/design-screens/${screenId}`, signal),
    enabled: !!screenId,
  });

export const useGaps = (id: string, filters: Filters = {}) =>
  useQuery({ queryKey: ["project", id, "gaps", filters], queryFn: () => list<Gap>(`/projects/${id}/gaps`, filters) });

export const useTestCases = (id: string, filters: Filters = {}) =>
  useQuery({
    queryKey: ["project", id, "test-cases", filters],
    queryFn: () => list<TestCase>(`/projects/${id}/test-cases`, filters),
  });

export const useTestCase = (id: string, caseId: string | null) =>
  useQuery({
    queryKey: ["project", id, "test-case", caseId],
    queryFn: ({ signal }) => api.get<TestCaseDetail>(`/projects/${id}/test-cases/${caseId}`, signal),
    enabled: !!caseId,
  });

export const useSuites = (id: string) =>
  useQuery({ queryKey: ["project", id, "suites"], queryFn: () => api.get<TestSuite[]>(`/projects/${id}/test-suites`) });

export const useBugs = (id: string, filters: Filters = {}) =>
  useQuery({
    queryKey: ["project", id, "bugs", filters],
    queryFn: () => list<BugReport>(`/projects/${id}/bugs`, filters),
    refetchInterval: (query) => (query.state.data?.some((b) => b.status === "generating") ? 2000 : false),
  });

export const useBug = (id: string, bugId: string | null) =>
  useQuery({
    queryKey: ["project", id, "bug", bugId],
    queryFn: ({ signal }) => api.get<BugReport>(`/projects/${id}/bugs/${bugId}`, signal),
    enabled: !!bugId,
    refetchInterval: (query) => (query.state.data?.status === "generating" ? 2000 : false),
  });

// ---- Phase 4 ------------------------------------------------------------------------------------

const live = (status: string | undefined, active: string[]) => (status && active.includes(status) ? 2000 : false);

export const useEnvironments = (id: string) =>
  useQuery({
    queryKey: ["project", id, "environments"],
    queryFn: () => api.get<TestEnvironment[]>(`/projects/${id}/environments`),
  });

export const useScripts = (id: string) =>
  useQuery({
    queryKey: ["project", id, "scripts"],
    queryFn: () => api.get<AutomationScript[]>(`/projects/${id}/automation/scripts`),
  });

export const useScript = (id: string, scriptId: string | null) =>
  useQuery({
    queryKey: ["project", id, "script", scriptId],
    queryFn: () => api.get<ScriptDetail>(`/projects/${id}/automation/scripts/${scriptId}`),
    enabled: !!scriptId,
  });

export const useRuns = (id: string) =>
  useQuery({
    queryKey: ["project", id, "runs"],
    queryFn: () => api.get<AutomationRun[]>(`/projects/${id}/automation/runs`),
    refetchInterval: (q) => (q.state.data?.some((r) => r.status === "queued" || r.status === "running") ? 2000 : false),
  });

export const useRun = (id: string, runId: string | null) =>
  useQuery({
    queryKey: ["project", id, "run", runId],
    queryFn: () => api.get<RunDetail>(`/projects/${id}/automation/runs/${runId}`),
    enabled: !!runId,
    refetchInterval: (q) => live(q.state.data?.status, ["queued", "running"]),
  });

export const useExploreSessions = (id: string) =>
  useQuery({
    queryKey: ["project", id, "explore"],
    queryFn: () => api.get<ExploreSession[]>(`/projects/${id}/automation/explore`),
    refetchInterval: (q) =>
      q.state.data?.some((s) => ["queued", "running", "awaiting_approval"].includes(s.status)) ? 2000 : false,
  });

export const useExploreSession = (id: string, sessionId: string | null) =>
  useQuery({
    queryKey: ["project", id, "explore-session", sessionId],
    queryFn: () => api.get<ExploreSession>(`/projects/${id}/automation/explore/${sessionId}`),
    enabled: !!sessionId,
    refetchInterval: (q) => live(q.state.data?.status, ["queued", "running", "awaiting_approval"]),
  });

// ---- Phase 5 ------------------------------------------------------------------------------------

export const useTraceability = (id: string, filters: Filters = {}) =>
  useQuery({
    queryKey: ["project", id, "traceability", filters],
    queryFn: () => api.get<TraceMatrix>(`/projects/${id}/traceability${qs(filters)}`),
    staleTime: 0, // derived from every other artifact: always recompute when opened
  });

export const useRequirementTrace = (id: string, reqId: string | null) =>
  useQuery({
    queryKey: ["project", id, "traceability", "req", reqId],
    queryFn: () => api.get<TraceRow>(`/projects/${id}/traceability/requirements/${reqId}`),
    staleTime: 0, // derived from every other artifact: always recompute when opened
    enabled: !!reqId,
  });

export const useImpactAnalyses = (id: string, reqId: string | null) =>
  useQuery({
    queryKey: ["project", id, "impact", reqId],
    queryFn: () => api.get<ImpactAnalysis[]>(`/projects/${id}/impact-analyses${qs({ requirement_id: reqId ?? undefined })}`),
    enabled: !!reqId,
  });

export const useImpact = (id: string, analysisId: string | null) =>
  useQuery({
    queryKey: ["project", id, "impact-analysis", analysisId],
    queryFn: () => api.get<ImpactAnalysis>(`/projects/${id}/impact-analyses/${analysisId}`),
    enabled: !!analysisId,
    refetchInterval: (q) => live(q.state.data?.status, ["suggesting"]),
  });

export const useAnalytics = (id: string, filters: Filters = {}) =>
  useQuery({
    queryKey: ["project", id, "analytics", filters],
    queryFn: () => api.get<Analytics>(`/projects/${id}/analytics${qs(filters)}`),
    staleTime: 0, // derived from every other artifact: always recompute when opened
  });

export const useThread = (id: string, entityType: EntityType, entityId: string | null) =>
  useQuery({
    queryKey: ["project", id, "thread", entityType, entityId],
    queryFn: () => api.get<Thread>(`/projects/${id}/comments${qs({ entity_type: entityType, entity_id: entityId ?? undefined })}`),
    enabled: !!entityId,
  });

export const useNotifications = () =>
  useQuery({
    queryKey: ["notifications"],
    queryFn: () => api.get<{ unread: number; items: NotificationItem[] }>("/notifications"),
    refetchInterval: 30_000,
  });

export const useMyAssignments = () =>
  useQuery({
    queryKey: ["my-assignments"],
    queryFn: () => api.get<{ entity_type: EntityType; entity_id: string; project_id: string; label: string; assigned_at: string }[]>("/me/assignments"),
  });

export const useGitHub = (id: string) =>
  useQuery({ queryKey: ["project", id, "github"], queryFn: () => api.get<GitHubStatus>(`/projects/${id}/github`) });

export const useCITokens = (id: string, enabled: boolean) =>
  useQuery({ queryKey: ["project", id, "ci-tokens"], queryFn: () => api.get<CIToken[]>(`/projects/${id}/ci-tokens`), enabled });
