import type {
  AcceptanceCriterionItem,
  AlignAIResolution,
  AlignAIRun,
  AlignAIState,
  AnalysisResult,
  AuthResponse,
  BriefDNAGraph,
  BriefDNAQueryResponse,
  BriefVersionItem,
  CategoryOption,
  ChangeRequestItem,
  CommentItem,
  DashboardOverview,
  DeliveryEvidenceItem,
  DoneProofState,
  ExtractedSourcePreview,
  InvitationItem,
  MilestoneItem,
  NotificationItem,
  ProgressSummary,
  ProjectAcceptanceItem,
  ProjectDetail,
  ProjectSummary,
  RequirementEvolutionResponse,
  RequirementItem,
  ScopeSimulationComparison,
  ScopeSimulationItem,
  SourceDoc,
  TaskItem,
  User,
  VerificationRunItem,
} from '../types/api';

function resolveApiBase(): string {
  const raw = (import.meta.env.VITE_API_BASE_URL || '').trim().replace(/\/+$/, '').replace(/\/api$/i, '');
  const isDefaultLocal8000 = /^https?:\/\/(localhost|127\.0\.0\.1):8000$/i.test(raw);
  const isAnyLocalTarget = /^https?:\/\/(localhost|127\.0\.0\.1)(:\d+)?$/i.test(raw);
  // In local Vite dev, prefer same-origin relative '/api' via Vite proxy when VITE_API_BASE_URL
  // is empty or points to default local backend 127.0.0.1:8000 / localhost:8000 — preventing spurious CORS preflights.
  if (import.meta.env.DEV) {
    if (!raw || isDefaultLocal8000) {
      return '';
    }
  }
  // Production safety guard: never allow a publicly hosted build to call a localhost backend.
  if (
    import.meta.env.PROD &&
    isAnyLocalTarget &&
    typeof window !== 'undefined' &&
    !['localhost', '127.0.0.1'].includes(window.location.hostname)
  ) {
    console.warn('[BriefReady] Ignoring localhost VITE_API_BASE_URL in public production host; configure an HTTPS backend URL.');
    return '';
  }
  return raw;
}

const API_BASE = resolveApiBase();
const TOKEN_KEY = 'briefready_token';

export function getApiUrl(path: string): string {
  const normalizedPath = path.startsWith('/') ? path : `/${path}`;
  return `${API_BASE}${normalizedPath}`;
}

export function getStoredToken(): string | null {
  try {
    if (typeof window !== 'undefined') {
      // Per-tab sessionStorage takes precedence so Freelancer Tab 1 and Customer Tab 2
      // can stay signed in simultaneously in the same browser without overwriting each other!
      if (typeof window.sessionStorage?.getItem === 'function') {
        const tabToken = window.sessionStorage.getItem(TOKEN_KEY);
        if (tabToken) return tabToken;
      }
      if (typeof window.localStorage?.getItem === 'function') {
        const sharedToken = window.localStorage.getItem(TOKEN_KEY);
        if (sharedToken && typeof window.sessionStorage?.setItem === 'function') {
          // Pin this tab to its initial session token so a later login in another tab won't hijack it
          window.sessionStorage.setItem(TOKEN_KEY, sharedToken);
        }
        return sharedToken;
      }
    }
  } catch {
    return null;
  }
  return null;
}

export function setStoredToken(token: string | null, opts?: { tabOnly?: boolean }): void {
  try {
    if (typeof window === 'undefined') return;
    const prevTabToken =
      typeof window.sessionStorage?.getItem === 'function' ? window.sessionStorage.getItem(TOKEN_KEY) : null;

    if (typeof window.sessionStorage?.setItem === 'function') {
      if (token) {
        window.sessionStorage.setItem(TOKEN_KEY, token);
      } else {
        window.sessionStorage.removeItem(TOKEN_KEY);
      }
    }

    if (typeof window.localStorage?.setItem === 'function') {
      if (token) {
        if (!opts?.tabOnly) {
          window.localStorage.setItem(TOKEN_KEY, token);
        }
      } else {
        // Only clear shared localStorage if it still belongs to this tab's session
        const shared = window.localStorage.getItem(TOKEN_KEY);
        if (!prevTabToken || shared === prevTabToken) {
          window.localStorage.removeItem(TOKEN_KEY);
        }
      }
    }
  } catch {
    // ignore storage restriction
  }
}

function formatHttpError(status: number, serverDetail: string | null, path: string): string {
  if (serverDetail && serverDetail.trim()) {
    return serverDetail.trim();
  }
  if (status === 400) return 'The request could not be processed. Please review your input and try again.';
  if (status === 401) {
    return path.includes('/auth/login')
      ? 'Invalid email or password. Please check your credentials and try again.'
      : 'Your session has expired or is unauthorized. Please sign in again.';
  }
  if (status === 403) return 'You do not have permission to access this resource.';
  if (status === 404) return 'The requested resource or endpoint could not be found.';
  if (status === 409) return 'This action conflicts with existing data (for example, duplicate email or already-applied decision).';
  if (status === 410) return 'This invitation link or verification code has expired or was already used.';
  if (status === 413) return 'The uploaded file is too large. Please upload a file under 10 MB.';
  if (status === 415) return 'Unsupported document format. Supported types: PDF, DOCX, TXT, MD, PNG, JPG.';
  if (status === 422) return 'Please check the form fields (for example, valid email address and password of at least 8 characters).';
  if (status === 429) return 'Too many requests or AI quota reached. Please wait a moment and retry.';
  if (status === 502 || status === 503 || status === 504) {
    return 'The BriefReady backend or AI service is temporarily unavailable or timed out. Your input is preserved — please retry.';
  }
  return `Unexpected server error (${status}). Please retry in a moment.`;
}

async function request<T>(path: string, options: RequestInit = {}): Promise<T> {
  const token = getStoredToken();
  const headers = new Headers(options.headers || {});
  // Only set Content-Type: application/json when sending a non-FormData body!
  // Setting Content-Type on GET requests forces unnecessary CORS OPTIONS preflights.
  if (options.body !== undefined && !(options.body instanceof FormData) && !headers.has('Content-Type')) {
    headers.set('Content-Type', 'application/json');
  }
  if (token) {
    headers.set('Authorization', `Bearer ${token}`);
  }

  let res: Response;
  try {
    res = await fetch(getApiUrl(path), {
      ...options,
      headers,
      credentials: 'include',
    });
  } catch (err) {
    if (err instanceof DOMException && err.name === 'AbortError') {
      throw new Error('Request timed out while waiting for the server. Your input is preserved — please retry.');
    }
    if (typeof navigator !== 'undefined' && navigator.onLine === false) {
      throw new Error('No internet or local network connection detected. Check your connection and retry.');
    }
    const isLocalHost =
      typeof window !== 'undefined' && ['localhost', '127.0.0.1'].includes(window.location.hostname);
    throw new Error(
      isLocalHost
        ? 'Cannot reach the BriefReady backend server (http://127.0.0.1:8000). Ensure the backend is running and try again.'
        : 'Cannot reach the BriefReady backend service right now. If the hosted server was asleep, wait 15–30 seconds and retry.'
    );
  }

  if (!res.ok) {
    let serverDetail: string | null = null;
    try {
      const errBody = await res.json();
      if (typeof errBody?.detail === 'string') {
        serverDetail = errBody.detail;
      } else if (Array.isArray(errBody?.detail)) {
        serverDetail = errBody.detail
          .map((d: { loc?: Array<string | number>; msg?: string }) => {
            const field = d.loc && d.loc.length > 1 ? String(d.loc[d.loc.length - 1]) : '';
            const cleanMsg = (d.msg || 'Invalid value').replace(/^Value error,\s*/i, '');
            return field ? `${field}: ${cleanMsg}` : cleanMsg;
          })
          .join('; ');
      }
    } catch {
      // response was not JSON (e.g. proxy 502 HTML or plain text)
    }
    throw new Error(formatHttpError(res.status, serverDetail, path));
  }
  return res.json() as Promise<T>;
}

export const api = {
  // System
  health: () => request<{ status: string; version: string }>('/api/health'),
  ready: () => request<{ status: string; database: string; ai_provider: Record<string, unknown> }>('/api/ready'),
  categories: () => request<CategoryOption[]>('/api/categories'),

  // Workflow A — Guest Instant Analysis (No auth required)
  analyseGuest: (payload: { request_text: string; project_category?: string | null; project_title?: string | null }) =>
    request<AnalysisResult>('/api/analyse', { method: 'POST', body: JSON.stringify(payload) }),

  clarifyGuest: (payload: {
    original_request: string;
    project_category?: string | null;
    project_title?: string | null;
    clarifications: Array<{ question_id: string; question: string; answer: string; answer_type: string }>;
  }) => request<AnalysisResult>('/api/analyse/clarify', { method: 'POST', body: JSON.stringify(payload) }),
  extractGuestSource: (form: FormData) =>
    request<ExtractedSourcePreview & { transient_notice?: string }>('/api/analyse/extract-source', {
      method: 'POST',
      body: form,
    }),

  // Auth
  register: (payload: { email: string; full_name: string; password: string; role: 'freelancer' | 'customer'; organization?: string }) =>
    request<AuthResponse>('/api/auth/register', { method: 'POST', body: JSON.stringify(payload) }),
  login: (payload: { email: string; password: string }) =>
    request<AuthResponse>('/api/auth/login', { method: 'POST', body: JSON.stringify(payload) }),
  logout: () => request<{ ok: boolean }>('/api/auth/logout', { method: 'POST' }),
  me: () => request<User>('/api/auth/me'),
  updateMe: (payload: { full_name?: string; organization?: string }) =>
    request<User>('/api/auth/me', { method: 'PATCH', body: JSON.stringify(payload) }),

  // Dashboard & Projects
  overview: () => request<DashboardOverview>('/api/dashboard/overview'),
  listProjects: () => request<ProjectSummary[]>('/api/projects'),
  createProject: (payload: {
    title: string;
    customer_name: string;
    customer_email?: string;
    category: string;
    initial_request: string;
    analyse_immediately: boolean;
    expected_delivery?: string;
  }) => request<{ project: ProjectSummary; analysis: AnalysisResult | null }>('/api/projects', { method: 'POST', body: JSON.stringify(payload) }),
  getProject: (id: string) => request<ProjectDetail>(`/api/projects/${id}`),
  updateProject: (id: string, payload: Record<string, unknown>) =>
    request<ProjectSummary>(`/api/projects/${id}`, { method: 'PATCH', body: JSON.stringify(payload) }),
  deleteProject: (id: string) => request<{ ok: boolean }>(`/api/projects/${id}`, { method: 'DELETE' }),
  analyseProject: (id: string) => request<AnalysisResult>(`/api/projects/${id}/analyse`, { method: 'POST' }),

  addSource: (projectId: string, form: FormData) =>
    request<SourceDoc & { vision_summary?: string | null; vision_model_used?: string | null; audio_timestamps?: Array<{ start: number; end: number; label: string; text: string }>; source_url?: string | null }>(
      `/api/projects/${projectId}/sources`,
      { method: 'POST', body: form }
    ),
  deleteSource: (projectId: string, sourceId: string) =>
    request<{ ok: boolean; deleted_source_id: string; source_code: string }>(
      `/api/projects/${projectId}/sources/${sourceId}`,
      { method: 'DELETE' }
    ),

  // Requirements & Questions
  updateRequirement: (reqId: string, payload: Partial<RequirementItem>) =>
    request<RequirementItem>(`/api/requirements/${reqId}`, { method: 'PATCH', body: JSON.stringify(payload) }),
  answerQuestion: (
    questionId: string,
    payload: { answer_type: string; answer_text: string; rerun_analysis: boolean; idempotency_key?: string }
  ) =>
    request<{
      question_id: string;
      status: string;
      answer_type?: string;
      answer?: string;
      answer_saved?: boolean;
      idempotent_replay?: boolean;
      readiness_score: number;
      analysis_updated: boolean;
      analysis_status?: 'updated' | 'skipped_uncertain' | 'not_requested' | 'failed';
      analysis_error?: string | null;
    }>(`/api/questions/${questionId}/answer`, { method: 'POST', body: JSON.stringify(payload) }),

  // Invitations
  listInvitations: (projectId: string) => request<InvitationItem[]>(`/api/projects/${projectId}/invitations`),
  createInvitation: (projectId: string, payload: { recipient_email?: string; recipient_name?: string; expiry_hours?: number }) =>
    request<InvitationItem>(`/api/projects/${projectId}/invitations`, { method: 'POST', body: JSON.stringify(payload) }),
  revokeInvitation: (invitationId: string) =>
    request<{ ok: boolean }>(`/api/invitations/${invitationId}`, { method: 'DELETE' }),
  inspectInvitation: (token: string) =>
    request<{
      valid: boolean;
      project_id: string;
      project_title: string;
      project_category: string;
      freelancer_name: string;
      recipient_email_required: boolean;
      recipient_email_hint?: string | null;
      recipient_name?: string | null;
      expires_at: string;
      email_otp_enabled?: boolean;
      email_otp_required?: boolean;
    }>(`/api/invitations/${token}`),
  requestInvitationOtp: (token: string, email: string) =>
    request<{ ok: boolean; email_delivery_mode: string; expires_in_minutes: number; message: string }>(
      `/api/invitations/${token}/request-otp`,
      { method: 'POST', body: JSON.stringify({ email }) }
    ),
  acceptInvitation: (token: string, payload: { email: string; full_name: string; password?: string; otp_code?: string }) =>
    request<{ project_id: string; email_ownership_verified?: boolean; verification_note?: string; auth: AuthResponse }>(
      `/api/invitations/${token}/accept`,
      {
        method: 'POST',
        body: JSON.stringify(payload),
      }
    ),

  // Briefs
  updateBrief: (briefId: string, payload: { label?: string; markdown_text?: string; content_json?: unknown; status?: string }) =>
    request<BriefVersionItem & { stale_approvals_invalidated?: number }>(`/api/briefs/${briefId}`, {
      method: 'PATCH',
      body: JSON.stringify(payload),
    }),
  approveBrief: (briefId: string, note?: string, expected_content_hash?: string) =>
    request<BriefVersionItem & { workflow_disclaimer: string; message?: string; idempotent_replay?: boolean }>(
      `/api/briefs/${briefId}/approve`,
      {
        method: 'POST',
        body: JSON.stringify({ note, expected_content_hash }),
      }
    ),

  // Plan, Milestones, Tasks, Progress
  generatePlan: (projectId: string) =>
    request<{ note: string; milestones: MilestoneItem[]; tasks: TaskItem[]; progress: ProgressSummary }>(
      `/api/projects/${projectId}/generate-plan`,
      { method: 'POST' }
    ),
  listMilestones: (projectId: string) => request<MilestoneItem[]>(`/api/projects/${projectId}/milestones`),
  createMilestone: (projectId: string, payload: { title: string; description?: string; sequence_order?: number; target_date?: string }) =>
    request<MilestoneItem>(`/api/projects/${projectId}/milestones`, { method: 'POST', body: JSON.stringify(payload) }),
  updateMilestone: (milestoneId: string, payload: { title?: string; description?: string; status?: 'not_started' | 'in_progress' | 'completed'; target_date?: string }) =>
    request<MilestoneItem>(`/api/milestones/${milestoneId}`, { method: 'PATCH', body: JSON.stringify(payload) }),
  listTasks: (projectId: string) => request<TaskItem[]>(`/api/projects/${projectId}/tasks`),
  createTask: (projectId: string, payload: Record<string, unknown>) =>
    request<TaskItem>(`/api/projects/${projectId}/tasks`, { method: 'POST', body: JSON.stringify(payload) }),
  updateTask: (taskId: string, payload: Record<string, unknown>) =>
    request<{ task: TaskItem; progress: ProgressSummary }>(`/api/tasks/${taskId}`, { method: 'PATCH', body: JSON.stringify(payload) }),
  deleteTask: (taskId: string) => request<{ ok: boolean }>(`/api/tasks/${taskId}`, { method: 'DELETE' }),
  getProgress: (projectId: string) => request<ProgressSummary>(`/api/projects/${projectId}/progress`),

  // Comments & Changes
  listComments: (projectId: string) => request<CommentItem[]>(`/api/projects/${projectId}/comments`),
  createComment: (projectId: string, payload: { content: string; comment_type: string; visibility: string }) =>
    request<CommentItem>(`/api/projects/${projectId}/comments`, { method: 'POST', body: JSON.stringify(payload) }),
  listChanges: (projectId: string) => request<ChangeRequestItem[]>(`/api/projects/${projectId}/changes`),
  createChange: (projectId: string, request_text: string) =>
    request<ChangeRequestItem>(`/api/projects/${projectId}/changes`, { method: 'POST', body: JSON.stringify({ request_text }) }),
  reviewChange: (changeId: string, payload: { decision: string; reviewer_note?: string; create_revised_brief: boolean }) =>
    request<ChangeRequestItem>(`/api/changes/${changeId}/review`, { method: 'POST', body: JSON.stringify(payload) }),

  // Assistant & Notifications
  askAssistant: (projectId: string, question: string) =>
    request<{ answer: string; provider_used: string; model_used: string; used_fallback: boolean; sources: Array<{ type: string; id: string; snippet: string }> }>(
      `/api/projects/${projectId}/assistant`,
      { method: 'POST', body: JSON.stringify({ question }) }
    ),
  notifications: () => request<NotificationItem[]>('/api/notifications'),
  markNotificationRead: (id: string) => request<{ ok: boolean }>(`/api/notifications/${id}/read`, { method: 'PATCH' }),

  // V4 AlignAI (Expectation Twin & Scope Mediator)
  getAlignAI: (projectId: string) => request<AlignAIState>(`/api/projects/${projectId}/alignai`),
  submitAlignAIPerspective: (
    projectId: string,
    payload: { responses: Record<string, string>; freeform_summary: string; submit: boolean; allow_llm?: boolean }
  ) =>
    request<{ submission: unknown; both_submitted: boolean; alignment_run_id?: string | null; alignment_score?: number | null }>(
      `/api/projects/${projectId}/alignai/perspective`,
      { method: 'POST', body: JSON.stringify(payload) }
    ),
  compareAlignAI: (projectId: string, allow_llm = true) =>
    request<AlignAIRun>(`/api/projects/${projectId}/alignai/compare`, {
      method: 'POST',
      body: JSON.stringify({ allow_llm }),
    }),
  mediateAlignAIFinding: (projectId: string, findingId: string, allow_llm = true) =>
    request<{
      finding_id: string;
      disagreement_category: string;
      neutral_summary: string;
      neutral_options: Array<{ label: string; resolution_type: string; suggested_wording: string }>;
      mediation_mode: string;
      disclaimer: string;
    }>(`/api/projects/${projectId}/alignai/findings/${findingId}/mediate?allow_llm=${allow_llm}`, {
      method: 'POST',
    }),
  proposeAlignAIResolution: (
    projectId: string,
    findingId: string,
    payload: { resolution_type: string; proposed_text: string }
  ) =>
    request<AlignAIResolution>(`/api/projects/${projectId}/alignai/findings/${findingId}/resolutions`, {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  approveAlignAIResolution: (projectId: string, resolutionId: string, approve = true) =>
    request<{
      resolution: AlignAIResolution;
      finding_status: string;
      mutually_approved: boolean;
      new_alignment_score?: number | null;
    }>(`/api/projects/${projectId}/alignai/resolutions/${resolutionId}/approve`, {
      method: 'POST',
      body: JSON.stringify({ approve }),
    }),

  // V7 BriefDNA (Living Project Knowledge Graph & GraphRAG)
  getBriefDNA: (projectId: string) => request<BriefDNAGraph>(`/api/projects/${projectId}/briefdna`),
  syncBriefDNA: (projectId: string) =>
    request<{ ok: boolean; nodes_count: number; edges_count: number; new_conflicts_detected: number }>(
      `/api/projects/${projectId}/briefdna/sync`,
      { method: 'POST' }
    ),
  queryBriefDNA: (projectId: string, query: string, max_depth = 2) =>
    request<BriefDNAQueryResponse>(`/api/projects/${projectId}/briefdna/query`, {
      method: 'POST',
      body: JSON.stringify({ query, max_depth }),
    }),
  getRequirementEvolution: (projectId: string, reqId: string) =>
    request<RequirementEvolutionResponse>(`/api/projects/${projectId}/briefdna/requirements/${reqId}/evolution`),
  resolveBriefDNAConflict: (
    projectId: string,
    conflictId: string,
    resolution: 'resolved_keep_original' | 'resolved_accept_new' | 'resolved_merged' | 'dismissed',
    note = ''
  ) =>
    request<{ id: string; status: string }>(
      `/api/projects/${projectId}/briefdna/conflicts/${conflictId}/resolve`,
      { method: 'POST', body: JSON.stringify({ resolution, note }) }
    ),

  // V7 Scope Simulator (What-If Impact Engine + Deterministic CPM)
  listSimulations: (projectId: string) =>
    request<ScopeSimulationItem[]>(`/api/projects/${projectId}/simulations`),
  createSimulation: (
    projectId: string,
    payload: {
      title?: string;
      change_prompt: string;
      hours_per_day?: string;
      hourly_rate?: string | null;
      baseline_budget?: string | null;
      working_days_per_week?: number;
      assumptions?: string[];
      task_overrides?: Array<{
        operation: 'add' | 'modify' | 'remove';
        target_task_id?: string | null;
        task_key: string;
        title: string;
        effort_hours?: string | null;
        duration_days?: string | null;
        extra_cost?: string;
        depends_on_keys?: string[];
      }>;
    }
  ) =>
    request<ScopeSimulationItem>(`/api/projects/${projectId}/simulations`, {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  updateSimulation: (
    projectId: string,
    simId: string,
    payload: {
      title?: string;
      hours_per_day?: string;
      hourly_rate?: string | null;
      baseline_budget?: string | null;
      working_days_per_week?: number;
      assumptions?: string[];
    }
  ) =>
    request<ScopeSimulationItem>(`/api/projects/${projectId}/simulations/${simId}`, {
      method: 'PATCH',
      body: JSON.stringify(payload),
    }),
  compareSimulations: (projectId: string, simulation_ids: string[]) =>
    request<ScopeSimulationComparison>(`/api/projects/${projectId}/simulations/compare`, {
      method: 'POST',
      body: JSON.stringify({ simulation_ids }),
    }),
  submitSimulationForApproval: (projectId: string, simId: string) =>
    request<{ ok: boolean; simulation_id: string; change_request_id: string; status: string }>(
      `/api/projects/${projectId}/simulations/${simId}/submit-for-approval`,
      { method: 'POST' }
    ),
  recalculateSimulation: (projectId: string, simId: string) =>
    request<ScopeSimulationItem>(`/api/projects/${projectId}/simulations/${simId}/recalculate`, {
      method: 'POST',
    }),
  deleteSimulation: (projectId: string, simId: string) =>
    request<{ ok: boolean; id: string; status: string }>(`/api/projects/${projectId}/simulations/${simId}`, {
      method: 'DELETE',
    }),

  // V7 DoneProof (Delivery Verification & Final Acceptance)
  getDoneProof: (projectId: string) => request<DoneProofState>(`/api/projects/${projectId}/doneproof`),
  regenerateDoneProofCriteria: (projectId: string) =>
    request<{ ok: boolean; count: number; criteria: AcceptanceCriterionItem[] }>(
      `/api/projects/${projectId}/doneproof/criteria/generate`,
      { method: 'POST' }
    ),
  addDoneProofCriterion: (
    projectId: string,
    payload: {
      title: string;
      expected_behavior: string;
      category?: string;
      verification_method?: string;
      required_evidence?: string;
      is_proposal?: boolean;
    }
  ) =>
    request<AcceptanceCriterionItem>(`/api/projects/${projectId}/doneproof/criteria`, {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  approveDoneProofCriterion: (projectId: string, criterionId: string) =>
    request<AcceptanceCriterionItem & { mutually_approved: boolean }>(
      `/api/projects/${projectId}/doneproof/criteria/${criterionId}/approve`,
      { method: 'POST' }
    ),
  humanReviewDoneProofCriterion: (
    projectId: string,
    criterionId: string,
    payload: { status: 'approved' | 'rejected'; note: string }
  ) =>
    request<AcceptanceCriterionItem>(
      `/api/projects/${projectId}/doneproof/criteria/${criterionId}/human-review`,
      { method: 'POST', body: JSON.stringify(payload) }
    ),
  proposeMutualWaiver: (
    projectId: string,
    payload: { criterion_id: string; verification_run_id?: string | null; reason: string }
  ) =>
    request<import('../types/api').AcceptanceWaiverItem>(
      `/api/projects/${projectId}/doneproof/waivers`,
      { method: 'POST', body: JSON.stringify(payload) }
    ),
  approveMutualWaiver: (projectId: string, waiverId: string) =>
    request<import('../types/api').AcceptanceWaiverItem & { mutually_approved: boolean }>(
      `/api/projects/${projectId}/doneproof/waivers/${waiverId}/approve`,
      { method: 'POST' }
    ),
  rejectMutualWaiver: (projectId: string, waiverId: string) =>
    request<import('../types/api').AcceptanceWaiverItem>(
      `/api/projects/${projectId}/doneproof/waivers/${waiverId}/reject`,
      { method: 'POST' }
    ),
  uploadDeliveryEvidence: (projectId: string, form: FormData) =>
    request<DeliveryEvidenceItem>(`/api/projects/${projectId}/doneproof/evidence`, {
      method: 'POST',
      body: form,
    }),
  deleteDeliveryEvidence: (projectId: string, evidenceId: string) =>
    request<{ ok: boolean; deleted_id: string }>(`/api/projects/${projectId}/doneproof/evidence/${evidenceId}`, {
      method: 'DELETE',
    }),
  runDoneProofVerification: (projectId: string, target_url?: string) =>
    request<VerificationRunItem>(`/api/projects/${projectId}/doneproof/verify`, {
      method: 'POST',
      body: JSON.stringify({ target_url: target_url || null }),
    }),
  getDoneProofReport: (projectId: string) =>
    request<{ project_id: string; project_title: string; markdown_report: string }>(
      `/api/projects/${projectId}/doneproof/report`
    ),
  submitFinalAcceptance: (
    projectId: string,
    payload: {
      decision: 'accepted' | 'revisions_requested';
      notes?: string;
      unverified_acknowledged?: boolean;
      waiver_reason?: string;
      verification_run_id?: string | null;
    }
  ) =>
    request<ProjectAcceptanceItem>(`/api/projects/${projectId}/doneproof/accept`, {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
};
