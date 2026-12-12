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

// Round 3 Modules: BriefDNA, Scope Simulator & DoneProof
export interface BriefDNANode {
  id: string;
  node_key: string;
  node_type: string;
  label: string;
  canonical_key: string;
  status: string;
  visibility: string;
  source_ref?: string | null;
  source_quote?: string | null;
  confidence: number;
  metadata?: Record<string, unknown>;
}

export interface BriefDNAEdge {
  id: string;
  from_node_id: string;
  to_node_id: string;
  relation_type: string;
  weight: number;
  evidence_quote?: string | null;
}

export interface CrossDocConflictItem {
  id: string;
  title: string;
  conflict_type: string;
  severity: string;
  statement_a: string;
  source_a_ref: string;
  statement_b: string;
  source_b_ref: string;
  nli_contradiction_score: number;
  status: 'open' | 'resolved' | 'dismissed';
  resolution_note?: string | null;
}

export interface BriefDNAState {
  project_id: string;
  viewer_role: string;
  stats: {
    total_nodes: number;
    total_edges: number;
    open_cross_conflicts: number;
    nodes_by_type: Record<string, number>;
  };
  nodes: BriefDNANode[];
  edges: BriefDNAEdge[];
  cross_conflicts: CrossDocConflictItem[];
}

export interface ScopeSimulationItem {
  id: string;
  project_id: string;
  name: string;
  scenario_type: string;
  creator_role: string;
  baseline_brief_version_id?: string | null;
  baseline_fingerprint: string;
  team_size: number;
  daily_capacity_hours: number;
  customer_quoted_rate_per_hour: number;
  buffer_pct: number;
  baseline_duration_days: number;
  simulated_duration_days: number;
  baseline_cost: number;
  simulated_cost: number;
  critical_path_task_ids: string[];
  schedule_result: {
    total_hours?: string;
    duration_days?: string;
    buffered_duration_days?: string;
    total_cost?: string;
    tasks?: Array<{
      task_id: string;
      title: string;
      hours: number;
      duration_days: number;
      early_start_day: number;
      early_finish_day: number;
      slack_days: number;
      is_critical: boolean;
    }>;
  };
  is_shared_with_customer: boolean;
  is_stale: boolean;
  stale_reason?: string | null;
  freelancer_internal_rate_per_hour?: number | null;
  internal_cost_estimate?: number | null;
  projected_margin?: number | null;
  created_at?: string | null;
}

export interface AcceptanceCriterionItem {
  id: string;
  criterion_code: string;
  title: string;
  description: string;
  verification_mode: string;
  source_quote?: string | null;
  is_exclusion_check: boolean;
  criterion_version: number;
  status: 'pending' | 'passed' | 'failed' | 'verification_unavailable' | 'waived' | 'human_approved';
  human_reviewed_role?: string | null;
  human_review_note?: string | null;
  latest_result?: {
    run_id: string;
    status: string;
    http_status?: number | null;
    evidence_summary: string;
    screenshot_sha256?: string | null;
    nli_label?: string | null;
    nli_score?: number | null;
  } | null;
}

export interface DoneProofState {
  project_id: string;
  ready_for_doneproof: boolean;
  blocker?: string | null;
  approved_brief_version_id?: string | null;
  approved_brief_label?: string | null;
  brief_content_hash?: string | null;
  criteria: AcceptanceCriterionItem[];
  evidences: Array<{
    id: string;
    evidence_type: string;
    target_url?: string | null;
    filename?: string | null;
    file_sha256?: string | null;
    preview: string;
    created_at?: string | null;
  }>;
  runs: Array<{
    id: string;
    worker_mode: string;
    overall_status: string;
    target_url?: string | null;
    passed_count: number;
    failed_count: number;
    unavailable_count: number;
    created_at?: string | null;
  }>;
  waivers: Array<{
    id: string;
    criterion_id: string;
    verification_run_id: string;
    reason: string;
    proposed_by_role: string;
    freelancer_approved: boolean;
    customer_approved: boolean;
    status: string;
  }>;
  final_acceptances: Array<{
    id: string;
    customer_decision: string;
    decision_note: string;
    verification_run_id: string;
    accepted_at?: string | null;
  }>;
}
