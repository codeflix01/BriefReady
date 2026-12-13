export interface User {
  id: string;
  email: string;
  full_name: string;
  role: 'freelancer' | 'customer' | 'admin';
  organization?: string | null;
  is_demo?: boolean;
  created_at: string;
}

export interface AuthResponse {
  access_token: string;
  token_type: string;
  expires_at: string;
  user: User;
}

export interface JudgeDemoResponse {
  active_role: 'freelancer' | 'customer';
  project_id: string;
  secondary_project_id: string;
  current_project_id?: string;
  workspace_url: string;
  demo_workspace_id?: string;
  role_switching_enabled?: boolean;
  auth: AuthResponse | null;
}

export interface CategoryOption {
  slug: string;
  label: string;
}

export interface RequirementItem {
  id: string;
  req_code: string;
  title: string;
  description: string;
  category: string;
  requirement_type: string;
  status: 'confirmed' | 'unclear' | 'missing' | 'rejected' | 'not_applicable';
  priority: 'high' | 'medium' | 'low';
  priority_source?: 'customer_confirmed' | 'ai_suggested' | 'pending';
  priority_score?: number;
  priority_justification?: string | null;
  verification_label?: string;
  source_id?: string | null;
  source_title?: string | null;
  source_filename?: string | null;
  source_type?: string | null;
  source_quote?: string | null;
  source_start: number;
  source_end: number;
  page_number: number;
  exact_match_verified: boolean;
  semantic_support: 'supported' | 'partial' | 'contradicted' | 'unsupported' | 'unverified';
  uncertainty_reason?: string | null;
  requires_human_review: boolean;
  human_corrected: boolean;
  provenance: string;
}

export interface MissingDecision {
  id: string;
  decision_id?: string;
  title: string;
  description: string;
  dimension: string;
  status: 'missing';
  decision_state?: string;
  priority: 'high' | 'medium' | 'low';
  priority_justification?: string | null;
  affected_deliverables?: string[];
  source_quote?: string | null;
  is_critical: boolean;
}

export interface ClarificationAnswerItem {
  id: string;
  answer_type: string;
  answer_text: string;
  answered_by_role: string;
  created_at: string;
}

export interface ClarificationQuestion {
  id: string;
  decision_id?: string;
  question_code: string;
  question: string;
  simple_question: string;
  priority: 'high' | 'medium' | 'low';
  priority_score?: number;
  priority_justification?: string | null;
  reason: string;
  dimension: string;
  status: string;
  resolution_status?: string;
  related_requirement_ids?: string[];
  source_evidence?: string | null;
  affected_deliverables?: string[];
  allows_open_answer?: boolean;
  generation_mode?: string;
  suggested_options: string[];
  answers?: ClarificationAnswerItem[];
}

export interface ConflictItem {
  id: string;
  title: string;
  description: string;
  severity: 'high' | 'medium' | 'low';
  quotes: string[];
  resolution_question: string;
}

export interface ReadinessCategory {
  category: string;
  label: string;
  weight: number;
  effective_weight: number;
  resolved: number;
  total: number;
  score: number;
  applicable: boolean;
}

export interface ReadinessResult {
  score: number;
  label: string;
  formula: string;
  categories: ReadinessCategory[];
  critical_unresolved: string[];
  score_reasons: string[];
  improvement_actions: string[];
  previous_score?: number | null;
  score_delta?: number | null;
  change_summary?: string[];
}

export interface BriefSectionItem {
  text: string;
  provenance: string;
  source_quote?: string | null;
}

export interface GeneratedBrief {
  project_title: string;
  project_objective: string;
  confirmed_scope: BriefSectionItem[];
  confirmed_functional_requirements: BriefSectionItem[];
  confirmed_non_functional_requirements: BriefSectionItem[];
  deliverables_checklist: BriefSectionItem[];
  design_preferences: string;
  constraints: BriefSectionItem[];
  responsibilities: string;
  deadline: string;
  budget: string;
  acceptance_criteria: string;
  dependencies: string[];
  open_decisions: string[];
  clarification_questions: string[];
  markdown: string;
}

export interface StageLog {
  stage: string;
  status: string;
  duration_ms: number;
  detail: string;
}

export interface AnalysisMetadata {
  correlation_id: string;
  provider_used: string;
  model_used: string;
  processing_mode?: 'llm_enhanced' | 'local_model' | 'deterministic_fallback';
  stage_modes?: Record<string, string>;
  critic_summary?: Record<string, unknown>;
  domain_profile?: Record<string, unknown>;
  what_changed?: string[];
  embedding_model?: string;
  embedding_is_neural?: boolean;
  nli_model?: string;
  nli_is_neural?: boolean;
  project_memory_hits?: number;
  used_fallback: boolean;
  fallback_notice?: string | null;
  latency_ms: number;
  prompt_tokens: number;
  completion_tokens: number;
  prompt_injection_warnings: string[];
  external_processing_notice: string;
  stage_logs: StageLog[];
}

export interface AnalysisResult {
  original_request: string;
  project_category: string;
  detected_category_confidence: number;
  category_overridden: boolean;
  requirements: RequirementItem[];
  confirmed_requirements: RequirementItem[];
  unclear_requirements: RequirementItem[];
  missing_decisions: MissingDecision[];
  clarification_questions: ClarificationQuestion[];
  conflicts: ConflictItem[];
  readiness: ReadinessResult;
  brief: GeneratedBrief;
  rag_context_used: Array<{ layer: string; title: string; score: number; authority: string }>;
  metadata: AnalysisMetadata;
}

export interface ProjectSummary {
  id: string;
  title: string;
  category: string;
  customer_name: string;
  customer_email?: string | null;
  status: string;
  my_role: 'freelancer' | 'customer';
  readiness_score: number;
  execution_progress_pct: number;
  expected_delivery?: string | null;
  confirmed_count: number;
  unclear_count: number;
  open_questions_count: number;
  pending_changes_count: number;
  latest_brief_status?: string | null;
  latest_brief_version: number;
  customer_joined: boolean;
  created_at?: string | null;
  updated_at?: string | null;
}

export interface DashboardOverview {
  stats: {
    total_projects: number;
    awaiting_clarification: number;
    under_review: number;
    approved_projects: number;
    active_projects: number;
    completed_projects: number;
    pending_customer_responses: number;
  };
  projects: ProjectSummary[];
}

export interface SourceDoc {
  id: string;
  source_code: string;
  source_type: string;
  title: string;
  filename?: string | null;
  content_text: string;
  extraction_status: string;
  extraction_warnings: string[];
  page_count: number;
  visibility: string;
  uploaded_by_id?: string | null;
  created_at: string;
}

export interface ExtractedSourcePreview {
  title: string;
  filename?: string | null;
  source_type: string;
  extraction_status: string;
  extraction_warnings: string[];
  page_count: number;
  content_text: string;
  vision_summary?: string | null;
  vision_model_used?: string | null;
  audio_timestamps?: Array<{ start: number; end: number; label: string; text: string }>;
  source_url?: string | null;
}

export interface BriefApprovalItem {
  id: string;
  user_id: string;
  user_role: string;
  user_name: string;
  note?: string | null;
  approved_at: string;
}

export type BriefApprovalStage =
  | 'draft'
  | 'awaiting_freelancer_approval'
  | 'awaiting_customer_approval'
  | 'mutually_approved'
  | 'superseded';

export interface BriefVersionItem {
  id: string;
  project_id: string;
  version_number: number;
  label: string;
  status: string;
  approval_stage?: BriefApprovalStage;
  content_json: GeneratedBrief;
  markdown_text: string;
  content_hash: string;
  source_references: string[];
  created_by_label: string;
  created_at: string;
  approvals: BriefApprovalItem[];
}

export interface ProjectJourneyStage {
  key: string;
  label: string;
  status: 'completed' | 'current' | 'upcoming';
  freelancer_section: 'overview' | 'requirements' | 'alignment' | 'execution' | 'collaboration';
  customer_section: 'overview' | 'questions' | 'brief' | 'progress';
}

export interface ProjectJourney {
  stages: ProjectJourneyStage[];
  next_recommended_action: {
    title: string;
    description: string;
    cta_label: string;
    target_section: string;
  };
  pending_decisions_count: number;
  unresolved_conflicts_count: number;
  unresolved_alignment_findings?: number;
  alignment_score?: number | null;
  both_perspectives_submitted?: boolean;
  latest_brief_approval_stage: BriefApprovalStage;
}

export interface ActivityLogItem {
  id: string;
  action: string;
  entity_type: string;
  details: Record<string, unknown>;
  created_at?: string | null;
}

export interface ProgressSummary {
  project_id: string;
  execution_progress_pct: number;
  unweighted_progress_pct: number;
  formula: string;
  progress_summary?: string;
  requirement_readiness_pct: number;
  total_tasks: number;
  completed_tasks: number;
  in_progress_tasks: number;
  under_review_tasks: number;
  pending_tasks: number;
  blocked_tasks: number;
  total_milestones: number;
  completed_milestones: number;
  current_milestone?: { id: string; title: string; status: string; target_date?: string | null } | null;
  upcoming_milestone?: { id: string; title: string; status: string; target_date?: string | null } | null;
  expected_delivery?: string | null;
}

export interface ProjectDetail {
  project: ProjectSummary;
  members: Array<{ user_id: string; full_name: string; email?: string | null; role: string; joined_at: string }>;
  sources: SourceDoc[];
  requirements: RequirementItem[];
  questions: ClarificationQuestion[];
  readiness: ReadinessResult;
  latest_analysis_run?: {
    id: string;
    correlation_id: string;
    provider_used: string;
    model_used: string;
    used_fallback: boolean;
    latency_ms: number;
    stage_logs: StageLog[];
    conflicts: ConflictItem[];
    warnings: string[];
    created_at: string;
  } | null;
  briefs: BriefVersionItem[];
  progress: ProgressSummary;
  journey?: ProjectJourney;
  recent_activity?: ActivityLogItem[];
}

export interface TaskItem {
  id: string;
  project_id: string;
  milestone_id?: string | null;
  requirement_id?: string | null;
  title: string;
  description: string;
  status: 'not_started' | 'in_progress' | 'blocked' | 'under_review' | 'completed';
  priority: 'high' | 'medium' | 'low';
  weight: number;
  is_applicable: boolean;
  is_ai_suggested: boolean;
  customer_visible: boolean;
  required_customer_input?: string | null;
  acceptance_check?: string | null;
  estimated_effort?: string | null;
  assumptions?: string[];
  planned_date?: string | null;
  completed_at?: string | null;
  depends_on: string[];
}

export interface MilestoneItem {
  id: string;
  project_id: string;
  title: string;
  description: string;
  sequence_order: number;
  status: 'not_started' | 'in_progress' | 'completed';
  target_date?: string | null;
  completed_at?: string | null;
}

export interface CommentItem {
  id: string;
  project_id: string;
  author_id: string;
  author_name: string;
  author_role: string;
  parent_id?: string | null;
  comment_type: 'comment' | 'feedback' | 'private_note';
  visibility: 'shared' | 'freelancer_only';
  content: string;
  created_at: string;
}

export interface ChangeRequestItem {
  id: string;
  project_id: string;
  baseline_brief_id?: string | null;
  requested_by_name: string;
  request_text: string;
  classification: string;
  impact_explanation: string;
  affected_deliverables: string[];
  affected_tasks: string[];
  affected_milestones: string[];
  decisions_required: string[];
  status: string;
  reviewer_note?: string | null;
  resulting_brief_version_id?: string | null;
  created_at: string;
  reviewed_at?: string | null;
}

export interface InvitationItem {
  id: string;
  project_id: string;
  token_prefix?: string;
  token?: string;
  invite_url?: string;
  recipient_email?: string | null;
  recipient_name?: string | null;
  passcode_protected?: boolean;
  status: string;
  expires_at: string;
  created_at?: string;
}

export interface NotificationItem {
  id: string;
  project_id?: string | null;
  kind: string;
  title: string;
  message: string;
  is_read: boolean;
  created_at: string;
}

export interface AlignAIPrompt {
  key: string;
  label: string;
  placeholder: string;
}

export interface AlignAISubmission {
  id: string;
  project_id?: string;
  user_id?: string;
  author_name?: string;
  role: 'customer' | 'freelancer';
  version_number?: number;
  status: 'draft' | 'submitted';
  prompts?: AlignAIPrompt[];
  responses?: Record<string, string>;
  freeform_summary?: string;
  submitted_at?: string | null;
  privacy_locked?: boolean;
  privacy_notice?: string;
}

export interface AlignAIResolution {
  id: string;
  finding_id: string;
  project_id: string;
  requirement_id?: string | null;
  resolution_type: string;
  proposed_text: string;
  source_references: string[];
  proposed_by_role: string;
  proposed_by_name: string;
  customer_approved: boolean;
  freelancer_approved: boolean;
  approval_status: 'pending_counterpart_approval' | 'mutually_approved' | 'rejected' | 'superseded';
  applied_at?: string | null;
  sync_summary?: Record<string, unknown>;
  resulting_brief_version_id?: string | null;
  created_at?: string | null;
}

export interface AlignAIFinding {
  id: string;
  alignment_run_id: string;
  project_id: string;
  requirement_id?: string | null;
  topic_title: string;
  customer_statement?: string | null;
  freelancer_statement?: string | null;
  customer_evidence_span?: Record<string, unknown>;
  freelancer_evidence_span?: Record<string, unknown>;
  original_evidence_quote?: string | null;
  original_source_code?: string | null;
  original_evidence_meta?: Record<string, unknown>;
  alignment_status:
    | 'aligned'
    | 'partially_aligned'
    | 'missing_counterpart_confirmation'
    | 'conflicting'
    | 'awaiting_clarification'
    | 'resolved';
  disagreement_category: string;
  exact_difference: string;
  why_it_matters: string;
  impact_level: 'high' | 'medium' | 'low';
  neutral_options: string[];
  mediation_evidence?: {
    visibility?: string;
    neutral_summary?: string;
    neutral_options?: Array<{ label: string; resolution_type: string; suggested_wording: string }>;
    mediation_mode?: string;
    disclaimer?: string;
    evidence?: Record<string, unknown>;
  };
  resolutions: AlignAIResolution[];
}

export interface AlignAIRun {
  id: string;
  correlation_id: string;
  customer_submission_version?: number;
  freelancer_submission_version?: number;
  is_stale?: boolean;
  stale_reason?: string | null;
  alignment_score: number;
  score_formula: string;
  score_breakdown: {
    numerator?: number;
    denominator?: number;
    counts?: Record<string, number>;
    coverage?: Record<string, unknown>;
  };
  critical_mismatches: string[];
  processing_mode: string;
  stage_modes: Record<string, string>;
  created_at: string;
  findings: AlignAIFinding[];
}

export interface AlignAIState {
  project_id: string;
  my_role: 'customer' | 'freelancer';
  dynamic_prompts: AlignAIPrompt[];
  prompt_generation_mode?: string;
  my_submission: AlignAISubmission | null;
  counterpart_submission: AlignAISubmission | null;
  both_submitted: boolean;
  latest_alignment_run: AlignAIRun | null;
  historical_runs_count?: number;
}

// ---------------------------------------------------------------------------
// V7: BriefDNA (Living Project Knowledge Graph & GraphRAG)
// ---------------------------------------------------------------------------
export interface BriefDNANode {
  id: string;
  canonical_key: string;
  node_type: string;
  label: string;
  summary: string;
  status: string;
  visibility: string;
  entity_ref_type?: string | null;
  entity_ref_id?: string | null;
  verification_state?: string;
  metadata: Record<string, unknown>;
}

export interface BriefDNAEdge {
  id: string;
  source_node_id: string;
  target_node_id: string;
  relation_type: string;
  weight: number;
  verification_state?: string;
  provenance?: string;
  evidence_quote?: string | null;
  metadata: Record<string, unknown>;
}

export interface CrossDocumentConflictItem {
  id: string;
  project_id: string;
  original_requirement_id?: string | null;
  original_source_id?: string | null;
  new_source_id?: string | null;
  conflict_type: string;
  severity: 'high' | 'medium' | 'low';
  original_quote?: string | null;
  new_quote?: string | null;
  explanation: string;
  nli_label?: string | null;
  nli_confidence?: number | null;
  affected_deliverables: string[];
  resolution_options: string[];
  status: string;
  resolution_note?: string | null;
  created_at?: string | null;
}

export interface BriefDNAGraph {
  project_id: string;
  viewer_role: string;
  stats: {
    total_nodes: number;
    total_edges: number;
    open_conflicts: number;
    type_counts: Record<string, number>;
  };
  nodes: BriefDNANode[];
  edges: BriefDNAEdge[];
  conflicts: CrossDocumentConflictItem[];
}

export interface BriefDNATraceStep {
  depth?: number;
  from?: string;
  from_node_id?: string;
  from_label?: string;
  relation?: string;
  edge_type?: string;
  to?: string;
  to_node_id?: string;
  to_label?: string;
}

export interface BriefDNAQueryResponse {
  answer: string;
  provider_used: string;
  model_used: string;
  processing_mode: string;
  used_fallback: boolean;
  retrieval: {
    seed_nodes: Array<{ id: string; node_type: string; label: string; score: number }>;
    traversed_nodes: Array<{ id: string; node_type: string; label: string; summary: string; depth: number; via_relations: string[] }>;
    traversed_edges: Array<{ source_node_id: string; target_node_id: string; relation_type: string }>;
    graph_trace: BriefDNATraceStep[];
  };
}

export interface RequirementEvolutionResponse {
  requirement: {
    id: string;
    req_code: string;
    title: string;
    description: string;
    status: string;
    requirement_type: string;
    semantic_support: string;
    human_corrected: boolean;
  };
  timeline: Array<{
    stage: string;
    timestamp?: string | null;
    label: string;
    detail: string;
  }>;
  connected_edges: Array<{
    relation_type: string;
    direction: string;
    node_id: string;
    node_type: string;
    node_label: string;
    node_status: string;
  }>;
}

// ---------------------------------------------------------------------------
// V7: Scope Simulator (What-If Impact Engine + Deterministic CPM)
// ---------------------------------------------------------------------------
export interface CpmTaskRow {
  task_key: string;
  title: string;
  change_tag: string;
  milestone_id?: string | null;
  requirement_id?: string | null;
  depends_on: string[];
  effort_hours?: string | null;
  duration_days: string;
  extra_cost: string;
  earliest_start: string;
  earliest_finish: string;
  latest_start: string;
  latest_finish: string;
  slack_days: string;
  is_critical: boolean;
}

export interface CpmScheduleResult {
  cycle_detected: boolean;
  cyclic_tasks: string[];
  active_task_count: number;
  total_effort_hours: string;
  project_working_days: string;
  project_calendar_days: string;
  labor_cost?: string | null;
  additional_expenses: string;
  total_estimated_cost?: string | null;
  baseline_budget?: string | null;
  critical_path: string[];
  directly_affected_tasks: string[];
  downstream_affected_tasks: string[];
  upstream_dependencies: string[];
  missing_estimates?: string[];
  missing_estimate_warnings?: string[];
  tasks: CpmTaskRow[];
}

export interface ScopeSimulationCalculation {
  cycle_detected?: boolean;
  cyclic_tasks?: string[];
  baseline: CpmScheduleResult;
  proposed: CpmScheduleResult;
  delta_effort_hours: string;
  delta_working_days: string;
  delta_calendar_days: string;
  delta_cost?: string | null;
  revised_estimated_budget?: string | null;
  impact_pending?: boolean;
  unestimated_changed_count?: number;
  estimate_status?: 'confirmed' | 'provisional_ai' | 'pending_estimates';
  provisional_override_keys?: string[];
  critical_path_changed: boolean;
  missing_estimates_warnings?: string[];
}

export interface ScopeSimulationItem {
  id: string;
  project_id: string;
  title: string;
  change_prompt: string;
  created_by_role: string;
  status: string;
  is_stale: boolean;
  stale_reason?: string | null;
  baseline_fingerprint?: string | null;
  baseline_mode?: 'approved_scope' | 'exploratory_draft' | string;
  scenario_revision?: number;
  scenario_content_hash?: string | null;
  currency?: string;
  hourly_rate?: string | null;
  baseline_budget?: string | null;
  proposed_customer_price?: string | null;
  hours_per_day: string;
  working_days_per_week: number;
  assumptions: string[];
  calculation: ScopeSimulationCalculation;
  impact_explanation: string;
  explanation_mode?: string;
  resulting_change_request_id?: string | null;
  overrides: Array<{
    id: string;
    operation: string;
    target_task_id?: string | null;
    task_key: string;
    title: string;
    effort_hours?: string | null;
    duration_days?: string | null;
    extra_cost: string;
    depends_on_keys: string[];
    notes: string;
  }>;
  created_at?: string | null;
}

export interface ScopeSimulationComparison {
  project_id: string;
  scenarios: Array<{
    id: string;
    title: string;
    status: string;
    is_stale: boolean;
    delta_effort_hours?: string | null;
    delta_working_days?: string | null;
    delta_calendar_days?: string | null;
    delta_cost?: string | null;
    revised_estimated_budget?: string | null;
    critical_path_changed?: boolean;
    cycle_detected?: boolean;
  }>;
}

// ---------------------------------------------------------------------------
// V7: DoneProof (Delivery Verification & Explicit Human Final Acceptance)
// ---------------------------------------------------------------------------
export interface AcceptanceCriterionItem {
  id: string;
  criterion_code: string;
  requirement_id?: string | null;
  brief_version_id?: string | null;
  title: string;
  expected_behavior: string;
  category: string;
  verification_method: string;
  required_evidence: string;
  is_approved_baseline: boolean;
  is_proposal: boolean;
  criterion_version?: number;
  approved_brief_hash?: string | null;
  freelancer_approved?: boolean;
  customer_approved?: boolean;
  human_review_status?: string | null;
  human_review_note?: string | null;
  human_reviewed_by_name?: string | null;
  created_at?: string | null;
}

export interface DeliveryEvidenceItem {
  id: string;
  evidence_type: string;
  title: string;
  filename?: string | null;
  source_url?: string | null;
  content_text: string;
  content_hash: string;
  size_bytes: number;
  uploaded_by_role: string;
  processing_status: string;
  extraction_warnings: string[];
  linked_requirement_ids: string[];
  linked_criterion_ids: string[];
  created_at?: string | null;
}

export interface VerificationResultItem {
  id: string;
  criterion_id: string;
  criterion_code: string;
  criterion_title: string;
  requirement_id?: string | null;
  status: string;
  verification_method: string;
  supporting_evidence_ids: string[];
  observed_result: string;
  expected_condition: string;
  explanation: string;
  limitations?: string | null;
  corrective_action?: string | null;
  browser_checks: Array<Record<string, unknown>>;
  nli_label?: string | null;
  nli_confidence?: number | null;
}

export interface VerificationRunItem {
  id: string;
  target_url?: string | null;
  status: string;
  browser_engine_used: string;
  worker_execution_id?: string | null;
  approved_brief_hash?: string | null;
  criterion_set_fingerprint?: string | null;
  evidence_set_fingerprint?: string | null;
  method_version?: string;
  is_stale?: boolean;
  stale_reason?: string | null;
  error_message?: string | null;
  screenshots?: Array<{ label: string; viewport: string; data_url: string }>;
  duration_ms: number;
  summary: Record<string, number>;
  limitations: string[];
  results: VerificationResultItem[];
  created_at?: string | null;
}

export interface ProjectAcceptanceItem {
  id: string;
  decision: string;
  accepted_by_name: string;
  accepted_by_role: string;
  notes?: string | null;
  unverified_acknowledged?: boolean;
  verification_run_id?: string | null;
  created_at?: string | null;
}

export interface AcceptanceWaiverItem {
  id: string;
  criterion_id: string;
  criterion_code: string;
  criterion_title: string;
  brief_version_id?: string | null;
  approved_brief_hash?: string | null;
  verification_run_id?: string | null;
  requested_by_role: string;
  requested_by_name: string;
  reason: string;
  freelancer_approved: boolean;
  customer_approved: boolean;
  status: 'pending_counterpart' | 'mutually_approved' | 'rejected' | string;
  created_at?: string | null;
  approved_at?: string | null;
}

export interface DoneProofState {
  project_id: string;
  viewer_role: string;
  has_approved_brief?: boolean;
  approved_brief_version?: number | null;
  approved_brief_hash?: string | null;
  browser_runtime: {
    available?: boolean;
    playwright_installed: boolean;
    chromium_available: boolean;
    engine: string;
    mode?: string;
    reason?: string | null;
  };
  criteria: AcceptanceCriterionItem[];
  evidence: DeliveryEvidenceItem[];
  latest_run: VerificationRunItem | null;
  run_history: Array<{
    id: string;
    status?: string;
    is_stale?: boolean;
    target_url?: string | null;
    browser_engine_used: string;
    summary: Record<string, number>;
    duration_ms: number;
    created_at?: string | null;
  }>;
  waivers?: AcceptanceWaiverItem[];
  acceptances: ProjectAcceptanceItem[];
}
