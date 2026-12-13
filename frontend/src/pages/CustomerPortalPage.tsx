import React, { useEffect, useRef, useState } from 'react';
import { useNavigate, useParams } from 'react-router-dom';
import {
  CheckCircle2,
  HelpCircle,
  ShieldCheck,
  MessageSquare,
  GitPullRequest,
  Bot,
  Loader2,
  ArrowRight,
  LayoutDashboard,
  FileCheck2,
  TrendingUp,
  AlertTriangle,
  RefreshCw,
  Clock,
  Scale,
  Copy,
  Check,
} from 'lucide-react';
import { Navbar } from '../components/Navbar';
import { AlignAIPanel } from '../components/AlignAIPanel';
import { ProjectJourneyBar } from '../components/ProjectJourneyBar';
import { StatusBadge } from '../components/StatusBadge';
import { SupportingMaterialsPanel } from '../components/SupportingMaterialsPanel';
import { BriefDNAPanel } from '../components/BriefDNAPanel';
import { ScopeSimulatorPanel } from '../components/ScopeSimulatorPanel';
import { DoneProofPanel } from '../components/DoneProofPanel';
import { api } from '../services/api';
import { useAuth } from '../context/AuthContext';
import {
  deriveBriefApprovalStage,
  formatBriefStageBadge,
  shouldShowYesNoButtons,
} from '../utils/questionHelpers';
import type {
  ChangeRequestItem,
  CommentItem,
  MilestoneItem,
  ProjectDetail,
  TaskItem,
} from '../types/api';

type PortalSection = 'overview' | 'questions' | 'brief' | 'progress';

interface QuestionUiState {
  phase: 'saving' | 'saved' | 'updating_analysis' | 'analysis_updated' | 'pending_saved' | 'analysis_failed' | 'error';
  selectedOption?: string;
  message: string;
}

export function CustomerPortalPage() {
  const { id } = useParams<{ id: string }>();
  const navigate = useNavigate();
  const { user, loading: authLoading } = useAuth();

  const [section, setSection] = useState<PortalSection>('overview');
  const [detail, setDetail] = useState<ProjectDetail | null>(null);
  const [tasks, setTasks] = useState<TaskItem[]>([]);
  const [milestones, setMilestones] = useState<MilestoneItem[]>([]);
  const [comments, setComments] = useState<CommentItem[]>([]);
  const [changes, setChanges] = useState<ChangeRequestItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [lastSyncedAt, setLastSyncedAt] = useState<Date | null>(null);
  const [copiedBrief, setCopiedBrief] = useState(false);
  const syncInFlightRef = useRef(false);
  const syncSeqRef = useRef(0);

  // Per-action busy & feedback states (no freezing entire portal, zero unhandled promises!)
  const [busyAction, setBusyAction] = useState<string | null>(null);
  const [questionStates, setQuestionStates] = useState<Record<string, QuestionUiState>>({});
  const [briefFeedback, setBriefFeedback] = useState<{ kind: 'success' | 'error'; message: string } | null>(null);
  const [progressFeedback, setProgressFeedback] = useState<{ kind: 'success' | 'error'; message: string } | null>(null);

  const [customAnswers, setCustomAnswers] = useState<Record<string, string>>({});
  const [feedbackText, setFeedbackText] = useState('');
  const [changeText, setChangeText] = useState('');
  const [assistantQ, setAssistantQ] = useState('');
  const [assistantReply, setAssistantReply] = useState<string | null>(null);

  const loadPortal = async (silent = false) => {
    if (!id) return;
    if (silent && syncInFlightRef.current) return;
    syncInFlightRef.current = true;
    const seq = ++syncSeqRef.current;
    try {
      const [det, tks, mss, cms, chs] = await Promise.all([
        api.getProject(id),
        api.listTasks(id),
        api.listMilestones(id),
        api.listComments(id),
        api.listChanges(id),
      ]);
      if (seq < syncSeqRef.current) return;
      setDetail(det);
      setTasks(tks);
      setMilestones(mss);
      setComments(cms);
      setChanges(chs);
      setLoadError(null);
      setLastSyncedAt(new Date());
    } catch (err) {
      if (!silent) {
        setLoadError(err instanceof Error ? err.message : 'Unable to access this project portal.');
      }
    } finally {
      syncInFlightRef.current = false;
      if (!silent) setLoading(false);
    }
  };

  useEffect(() => {
    if (!authLoading && !user) {
      navigate('/auth?mode=login');
      return;
    }
    if (user && id) {
      syncSeqRef.current += 1;
      setDetail(null);
      setTasks([]);
      setMilestones([]);
      setComments([]);
      setChanges([]);
      setLoadError(null);
      void loadPortal();
    }
  }, [user?.id, user?.role, authLoading, id]);

  // Lightweight authenticated auto-sync polling (3s cadence, pauses when tab hidden, never disrupts unsaved inputs or AlignAI drafts)
  useEffect(() => {
    if (!user || !id) return;
    const tick = () => {
      if (typeof document !== 'undefined' && document.hidden) return;
      void loadPortal(true);
    };
    const timer = window.setInterval(tick, 3000);
    const onVis = () => {
      if (!document.hidden) void loadPortal(true);
    };
    document.addEventListener('visibilitychange', onVis);
    window.addEventListener('focus', onVis);
    return () => {
      window.clearInterval(timer);
      document.removeEventListener('visibilitychange', onVis);
      window.removeEventListener('focus', onVis);
    };
  }, [user, id]);

  /**
   * Fixed Two-Phase Quick-Answer Handler:
   * Phase 1: Persist the customer's answer immediately (fast, idempotent, NEVER lost if AI reanalysis fails).
   * Phase 2: For definitive answers, refresh project analysis transparently with retry support.
   * For 'not_sure' / 'decide_later', keep the decision visibly PENDING (never confirmed!).
   */
  const submitAnswer = async (
    qId: string,
    answer_type: 'yes' | 'no' | 'not_sure' | 'custom' | 'decide_later',
    textOverride?: string
  ) => {
    if (!id) return;
    const currentState = questionStates[qId];
    if (currentState?.phase === 'saving' || currentState?.phase === 'updating_analysis') {
      return; // Prevent duplicate submissions during active processing
    }

    const answer_text = (textOverride ?? customAnswers[qId] ?? answer_type.replace('_', ' ')).trim();
    if (answer_type === 'custom' && !answer_text) {
      setQuestionStates((prev) => ({
        ...prev,
        [qId]: { phase: 'error', message: 'Please type an answer or choose one of the options above.' },
      }));
      return;
    }

    setQuestionStates((prev) => ({
      ...prev,
      [qId]: {
        phase: 'saving',
        selectedOption: answer_text,
        message: 'Saving answer...',
      },
    }));

    try {
      const saveRes = await api.answerQuestion(qId, {
        answer_type,
        answer_text,
        rerun_analysis: false,
        idempotency_key: `${qId}:${answer_type}:${answer_text.slice(0, 40)}`,
      });
      setCustomAnswers((p) => ({ ...p, [qId]: '' }));

      // Uncertain choices stay PENDING (never confirmed) and do not need AI reanalysis
      if (answer_type === 'not_sure' || answer_type === 'decide_later') {
        await loadPortal();
        setQuestionStates((prev) => ({
          ...prev,
          [qId]: {
            phase: 'pending_saved',
            selectedOption: answer_text,
            message: 'Answer saved · Marked as pending (still undecided — not treated as confirmed).',
          },
        }));
        return;
      }

      // Immediately confirm persistence BEFORE starting slower AI reanalysis
      setQuestionStates((prev) => ({
        ...prev,
        [qId]: {
          phase: 'updating_analysis',
          selectedOption: answer_text,
          message: `Answer saved (${saveRes.answer || answer_text}) · Updating project analysis...`,
        },
      }));

      try {
        await api.analyseProject(id);
        await loadPortal();
        setQuestionStates((prev) => ({
          ...prev,
          [qId]: {
            phase: 'analysis_updated',
            selectedOption: answer_text,
            message: 'Answer saved · Analysis updated',
          },
        }));
      } catch {
        // Saved answer is 100% preserved in DB even if AI reanalysis fails!
        await loadPortal();
        setQuestionStates((prev) => ({
          ...prev,
          [qId]: {
            phase: 'analysis_failed',
            selectedOption: answer_text,
            message: 'Answer saved · Analysis update failed — retry available',
          },
        }));
      }
    } catch (err) {
      setQuestionStates((prev) => ({
        ...prev,
        [qId]: {
          phase: 'error',
          selectedOption: answer_text,
          message: err instanceof Error ? err.message : 'Could not save your answer. Please retry.',
        },
      }));
    }
  };

  const handleRetryAnalysis = async (qId: string) => {
    if (!id) return;
    setQuestionStates((prev) => ({
      ...prev,
      [qId]: {
        ...(prev[qId] || {}),
        phase: 'updating_analysis',
        message: 'Answer saved · Updating project analysis...',
      },
    }));
    try {
      await api.analyseProject(id);
      await loadPortal();
      setQuestionStates((prev) => ({
        ...prev,
        [qId]: {
          ...(prev[qId] || {}),
          phase: 'analysis_updated',
          message: 'Answer saved · Analysis updated',
        },
      }));
    } catch {
      setQuestionStates((prev) => ({
        ...prev,
        [qId]: {
          ...(prev[qId] || {}),
          phase: 'analysis_failed',
          message: 'Answer saved · Analysis update failed — retry available',
        },
      }));
    }
  };

  const handleCustomerReanalyse = async () => {
    if (!id) return;
    setBusyAction('analyse');
    try {
      await api.analyseProject(id);
      await loadPortal();
    } finally {
      setBusyAction(null);
    }
  };

  const handleApproveBrief = async (briefId: string, expectedHash: string) => {
    setBusyAction(`approve-brief:${briefId}`);
    setBriefFeedback(null);
    syncSeqRef.current += 1;
    try {
      const res = await api.approveBrief(briefId, 'Approved via Customer Portal', expectedHash);
      setDetail((prev) => {
        if (!prev) return prev;
        const updatedBriefs = prev.briefs.map((b) => (b.id === res.id ? { ...b, ...res } : b));
        return { ...prev, briefs: updatedBriefs };
      });
      await loadPortal();
      const stage = deriveBriefApprovalStage(res);
      const msg =
        res.message ||
        (stage === 'mutually_approved'
          ? 'Mutually approved — ready for execution.'
          : 'Customer approved. Awaiting freelancer approval.');
      setBriefFeedback({ kind: 'success', message: msg });
    } catch (err) {
      await loadPortal();
      setBriefFeedback({
        kind: 'error',
        message: err instanceof Error ? err.message : 'Could not record your approval. Please review the latest draft and retry.',
      });
    } finally {
      setBusyAction(null);
    }
  };

  const handleSubmitFeedback = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!id || !feedbackText.trim()) return;
    setBusyAction('feedback');
    setProgressFeedback(null);
    try {
      await api.createComment(id, { content: feedbackText.trim(), comment_type: 'feedback', visibility: 'shared' });
      setFeedbackText('');
      await loadPortal();
      setProgressFeedback({ kind: 'success', message: 'Your feedback was shared with your freelancer.' });
    } catch (err) {
      setProgressFeedback({
        kind: 'error',
        message: err instanceof Error ? err.message : 'Could not post feedback. Please retry.',
      });
    } finally {
      setBusyAction(null);
    }
  };

  const handleSubmitChange = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!id || !changeText.trim()) return;
    setBusyAction('change');
    setProgressFeedback(null);
    try {
      await api.createChange(id, changeText.trim());
      setChangeText('');
      await loadPortal();
      setProgressFeedback({
        kind: 'success',
        message: 'Change request submitted! Your freelancer will review the scope impact.',
      });
    } catch (err) {
      setProgressFeedback({
        kind: 'error',
        message: err instanceof Error ? err.message : 'Could not submit change request. Please retry.',
      });
    } finally {
      setBusyAction(null);
    }
  };

  const handleAskAssistant = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!id || !assistantQ.trim()) return;
    setBusyAction('assistant');
    setProgressFeedback(null);
    try {
      const resp = await api.askAssistant(id, assistantQ.trim());
      setAssistantReply(resp.answer);
      setAssistantQ('');
    } catch (err) {
      setProgressFeedback({
        kind: 'error',
        message: err instanceof Error ? err.message : 'Could not get an answer right now. Please retry.',
      });
    } finally {
      setBusyAction(null);
    }
  };

  if (authLoading || loading) {
    return (
      <div className="min-h-screen bg-[#F8F7F2] flex flex-col">
        <Navbar />
        <div className="flex-1 flex items-center justify-center text-[#646464] gap-2">
          <Loader2 className="w-5 h-5 animate-spin text-[#4565EF]" />
          Loading your project portal...
        </div>
      </div>
    );
  }

  if (!detail) {
    return (
      <div className="min-h-screen bg-[#F8F7F2] flex flex-col">
        <Navbar />
        <div className="flex-1 max-w-xl mx-auto px-4 py-16 text-center space-y-4">
          <AlertTriangle className="w-10 h-10 text-[#DC2626] mx-auto" />
          <h1 className="text-xl font-bold text-[#171717]">Unable to open project portal</h1>
          <p className="text-sm text-[#646464]">{loadError || 'Project not found.'}</p>
          <button
            type="button"
            onClick={() => void loadPortal()}
            className="px-5 py-2.5 rounded-full bg-[#171717] text-white text-xs font-bold cursor-pointer"
          >
            Retry
          </button>
        </div>
      </div>
    );
  }

  const openAndPendingQuestions = detail.questions.filter((q) => q.status === 'open' || q.status === 'pending');
  const answeredQuestions = detail.questions.filter((q) => q.status === 'answered');
  const confirmed = detail.requirements.filter((r) => r.status === 'confirmed' && r.requirement_type !== 'negative_constraint');
  const exclusions = detail.requirements.filter((r) => r.requirement_type === 'negative_constraint');
  const unclear = detail.requirements.filter((r) => r.status === 'unclear');

  const latestBrief = detail.briefs[0];
  const latestBriefStage = latestBrief ? deriveBriefApprovalStage(latestBrief) : 'draft';
  const latestStageBadge = formatBriefStageBadge(latestBriefStage);
  const customerApprovedLatest = Boolean(
    latestBrief?.approvals.some((a) => a.user_role === 'customer' || a.user_id === user?.id)
  );
  const freelancerApprovedLatest = Boolean(latestBrief?.approvals.some((a) => a.user_role === 'freelancer'));

  const nextAction = detail.journey?.next_recommended_action;
  const alignmentScore = detail.journey?.alignment_score ?? null;
  const unresolvedAlignCount = detail.journey?.unresolved_alignment_findings ?? detail.journey?.unresolved_conflicts_count ?? 0;

  const completedTasksList = tasks.filter((t) => t.status === 'completed');
  const currentWorkTasks = tasks.filter((t) => t.status === 'in_progress' || t.status === 'under_review');
  const remainingTasks = tasks.filter((t) => t.status === 'not_started' || t.status === 'blocked');
  const freelancerProgressNotes = comments
    .filter((c) => c.author_role === 'freelancer' && c.visibility === 'shared')
    .slice(-4)
    .reverse();

  const openAlignAISection = () => {
    setSection('questions');
    setTimeout(() => {
      document.getElementById('portal-alignai')?.scrollIntoView({ behavior: 'smooth', block: 'start' });
    }, 120);
  };

  const portalNav: Array<{ id: PortalSection; label: string; icon: React.ReactNode; badge?: number }> = [
    { id: 'overview', label: 'Project Overview', icon: <LayoutDashboard className="w-4 h-4" /> },
    { id: 'questions', label: 'Questions & Expectations', icon: <HelpCircle className="w-4 h-4" />, badge: openAndPendingQuestions.length || undefined },
    { id: 'brief', label: 'Approve Project Brief', icon: <FileCheck2 className="w-4 h-4" />, badge: latestBrief && !customerApprovedLatest && latestBriefStage !== 'mutually_approved' ? 1 : undefined },
    { id: 'progress', label: 'Progress & Feedback', icon: <TrendingUp className="w-4 h-4" /> },
  ];

  const handleNavigateSection = (target: string) => {
    const valid: PortalSection[] = ['overview', 'questions', 'brief', 'progress'];
    if (valid.includes(target as PortalSection)) {
      setSection(target as PortalSection);
      window.scrollTo({ top: 0, behavior: 'smooth' });
    }
  };

  return (
    <div className="min-h-screen bg-[#F8F7F2] flex flex-col">
      <Navbar />

      <main className="flex-1 max-w-6xl w-full mx-auto px-4 sm:px-6 py-6 space-y-6">
        {/* Clean Customer Header */}
        <header className="editorial-card p-6 flex flex-wrap items-center justify-between gap-4">
          <div>
            <div className="flex flex-wrap items-center gap-2.5">
              <h1 className="text-2xl sm:text-3xl font-extrabold text-[#171717]">{detail.project.title}</h1>
              <StatusBadge status={detail.project.status} />
            </div>
            <p className="text-xs text-[#646464] mt-1">
              Shared customer portal · Everything you answer or approve syncs directly with your freelancer.
              {lastSyncedAt && (
                <span className="ml-2 font-semibold text-[#4565EF]">
                  · Auto-synced · Last updated {lastSyncedAt.toLocaleTimeString()}
                </span>
              )}
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={() => handleNavigateSection('brief')}
              className="inline-flex items-center gap-1.5 px-4 py-2.5 rounded-full border border-[#171717] bg-white hover:bg-[#171717] hover:text-white text-[#171717] text-xs font-bold cursor-pointer transition-colors"
            >
              <FileCheck2 className="w-3.5 h-3.5 text-[#4565EF]" />
              View Project Brief
            </button>
            {nextAction && (
              <button
                type="button"
                onClick={() => handleNavigateSection(nextAction.target_section)}
                className="inline-flex items-center gap-2 px-5 py-2.5 rounded-full bg-[#4565EF] hover:bg-[#3251DB] text-white text-xs font-extrabold cursor-pointer transition-colors"
              >
                {nextAction.cta_label}
                <ArrowRight className="w-4 h-4" />
              </button>
            )}
          </div>
        </header>

        {/* Guided 7-Stage Journey Indicator */}
        <ProjectJourneyBar
          journey={detail.journey}
          role="customer"
          onNavigateSection={handleNavigateSection}
          compact
        />

        {/* Simplified 4-Section Customer Navigation */}
        <nav aria-label="Customer portal sections" className="grid grid-cols-2 lg:grid-cols-4 gap-2 bg-white p-2 rounded-3xl border-2 border-[#171717]">
          {portalNav.map((item) => {
            const active = section === item.id;
            return (
              <button
                key={item.id}
                type="button"
                onClick={() => setSection(item.id)}
                className={`flex items-center justify-center gap-2 px-4 py-2.5 rounded-2xl text-xs font-bold transition-all cursor-pointer ${
                  active ? 'bg-[#171717] text-white shadow-sm' : 'text-[#404040] hover:bg-[#F8F7F2]'
                }`}
              >
                {item.icon}
                <span>{item.label}</span>
                {item.badge !== undefined && item.badge > 0 && (
                  <span
                    className={`px-2 py-0.5 rounded-full text-[10px] font-extrabold ${
                      active ? 'bg-[#FFC83D] text-[#171717]' : 'bg-[#FFF0E8] text-[#C2410C]'
                    }`}
                  >
                    {item.badge}
                  </span>
                )}
              </button>
            );
          })}
        </nav>

        {/* ===================================================================== */}
        {/* SECTION 1: PROJECT OVERVIEW (Plain Language + Prominent Continue)     */}
        {/* ===================================================================== */}
        {section === 'overview' && (
          <div className="space-y-6">
            {/* Prominent Next Step Card */}
            {nextAction && (
              <div className="rounded-3xl bg-[#171717] text-white p-6 flex flex-wrap items-center justify-between gap-4">
                <div className="space-y-1 max-w-2xl">
                  <div className="text-xs font-bold uppercase tracking-wider text-[#FFC83D]">What Happens Next</div>
                  <h2 className="text-xl font-extrabold">{nextAction.title}</h2>
                  <p className="text-sm text-[#D4D2CB]">{nextAction.description}</p>
                </div>
                <button
                  type="button"
                  onClick={() => handleNavigateSection(nextAction.target_section)}
                  className="inline-flex items-center gap-2 px-6 py-3 rounded-full bg-[#FFC83D] hover:bg-[#F5BA26] text-[#171717] text-sm font-extrabold cursor-pointer"
                >
                  Continue
                  <ArrowRight className="w-4 h-4" />
                </button>
              </div>
            )}

            {/* Three Distinct Metrics + Brief Approval */}
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
              <div className="editorial-card p-5 space-y-1.5">
                <div className="text-xs font-bold uppercase tracking-wider text-[#646464]">Brief Clarity &amp; Decisions</div>
                <div className="text-3xl font-extrabold text-[#4565EF]" style={{ fontFamily: 'var(--font-display)' }}>
                  {Math.round(detail.project.readiness_score)}%
                </div>
                <p className="text-xs text-[#646464]">
                  {openAndPendingQuestions.length === 0
                    ? `${answeredQuestions.length} answered · all clear`
                    : `${openAndPendingQuestions.length} open · ${answeredQuestions.length} answered`}
                </p>
              </div>

              <div className="editorial-card p-5 space-y-1.5">
                <div className="text-xs font-bold uppercase tracking-wider text-[#646464]">Expectation Alignment (AlignAI)</div>
                <div className="text-3xl font-extrabold text-[#7C3AED]" style={{ fontFamily: 'var(--font-display)' }}>
                  {alignmentScore !== null ? `${Math.round(alignmentScore)}%` : 'Pending'}
                </div>
                <p className="text-xs text-[#646464]">
                  {unresolvedAlignCount > 0
                    ? `${unresolvedAlignCount} expectation difference(s) to resolve`
                    : alignmentScore !== null
                    ? 'Expectations aligned'
                    : 'Share your understanding in Questions & Expectations'}
                </p>
              </div>

              <div className="editorial-card p-5 space-y-1.5">
                <div className="text-xs font-bold uppercase tracking-wider text-[#646464]">Your Brief Approval</div>
                <div className="pt-1">
                  <span className={`inline-flex px-3 py-1 rounded-full border text-xs font-bold ${latestStageBadge.classes}`}>
                    {latestStageBadge.label}
                  </span>
                </div>
                <p className="text-xs text-[#646464]">
                  {customerApprovedLatest
                    ? 'You approved the latest version.'
                    : 'Please review and approve when ready.'}
                </p>
              </div>

              <div className="editorial-card p-5 space-y-1.5">
                <div className="text-xs font-bold uppercase tracking-wider text-[#646464]">Work Completed (BriefSync)</div>
                <div className="text-3xl font-extrabold text-[#15803D]" style={{ fontFamily: 'var(--font-display)' }}>
                  {Math.round(detail.progress.execution_progress_pct)}%
                </div>
                <p className="text-xs text-[#646464]">
                  {detail.progress.completed_tasks} of {detail.progress.total_tasks} tasks completed
                </p>
              </div>
            </div>

            {/* Prominent AlignAI Shortcut whenever unresolved expectations exist */}
            {unresolvedAlignCount > 0 && (
              <div className="rounded-3xl bg-[#F7EFFB] border-2 border-[#7C3AED] p-5 flex flex-wrap items-center justify-between gap-4">
                <div className="space-y-0.5">
                  <div className="text-xs font-bold uppercase tracking-wider text-[#581C87] flex items-center gap-1.5">
                    <Scale className="w-4 h-4" /> AlignAI · Expectation Twin &amp; AI Scope Mediator
                  </div>
                  <div className="text-sm font-bold text-[#171717]">
                    {unresolvedAlignCount} expectation difference{unresolvedAlignCount === 1 ? '' : 's'} ready for neutral review and mutual agreement.
                  </div>
                </div>
                <button
                  type="button"
                  onClick={openAlignAISection}
                  className="inline-flex items-center gap-1.5 px-5 py-2.5 rounded-full bg-[#581C87] hover:bg-[#171717] text-white text-xs font-bold cursor-pointer transition-colors"
                >
                  <Scale className="w-3.5 h-3.5" />
                  Resolve Expectations
                </button>
              </div>
            )}

            {/* Prominent BriefSync — Project Tracking Section (Reduces Status-Check Messaging!) */}
            <section aria-label="BriefSync Project Tracking" className="editorial-card p-6 space-y-5">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div>
                  <span className="text-[11px] font-bold uppercase tracking-wider text-[#4565EF]">
                    BriefSync — Project Tracking
                  </span>
                  <h2 className="text-xl font-bold text-[#171717] mt-0.5">
                    Live Work Progress ({Math.round(detail.progress.execution_progress_pct)}%)
                  </h2>
                  <p className="text-xs text-[#646464] mt-0.5">
                    Expected delivery: <strong className="text-[#171717]">{detail.project.expected_delivery || 'To be confirmed'}</strong>
                    {lastSyncedAt && ` · Last updated ${lastSyncedAt.toLocaleTimeString()}`}
                  </p>
                </div>
                <button
                  type="button"
                  onClick={() => handleNavigateSection('progress')}
                  className="inline-flex items-center gap-1.5 px-5 py-2.5 rounded-full bg-[#171717] hover:bg-[#4565EF] text-white text-xs font-bold cursor-pointer transition-colors"
                >
                  <TrendingUp className="w-3.5 h-3.5 text-[#FFC83D]" />
                  Track Project
                </button>
              </div>

              <p className="text-sm text-[#404040] font-medium">{detail.progress.progress_summary}</p>
              <div className="w-full h-3.5 bg-[#F0EFEA] rounded-full overflow-hidden border border-[#E3E1DC]">
                <div
                  className="h-full bg-[#5AC484] rounded-full transition-all"
                  style={{ width: `${detail.progress.execution_progress_pct}%` }}
                />
              </div>

              {/* Completed vs Current Work vs Remaining Work */}
              <div className="grid grid-cols-1 md:grid-cols-3 gap-3 text-xs">
                <div className="p-4 rounded-2xl bg-[#EBF9F0] border border-[#5AC484]/60 space-y-1.5">
                  <div className="font-bold uppercase tracking-wider text-[#14532D]">
                    Completed Deliverables ({completedTasksList.length})
                  </div>
                  {completedTasksList.length === 0 ? (
                    <p className="text-[#14532D]/70">No completed tasks yet.</p>
                  ) : (
                    <ul className="space-y-1 text-[#171717]">
                      {completedTasksList.slice(0, 4).map((t) => (
                        <li key={t.id} className="font-medium">✓ {t.title}</li>
                      ))}
                    </ul>
                  )}
                </div>

                <div className="p-4 rounded-2xl bg-[#EEF2FF] border border-[#4565EF]/40 space-y-1.5">
                  <div className="font-bold uppercase tracking-wider text-[#1E3A8A]">
                    Current Work ({currentWorkTasks.length})
                  </div>
                  {currentWorkTasks.length === 0 ? (
                    <p className="text-[#1E3A8A]/70">No tasks actively in progress right now.</p>
                  ) : (
                    <ul className="space-y-1 text-[#171717]">
                      {currentWorkTasks.slice(0, 4).map((t) => (
                        <li key={t.id} className="font-medium">• {t.title}</li>
                      ))}
                    </ul>
                  )}
                </div>

                <div className="p-4 rounded-2xl bg-[#F8F7F2] border border-[#E3E1DC] space-y-1.5">
                  <div className="font-bold uppercase tracking-wider text-[#404040]">
                    Remaining Work ({remainingTasks.length})
                  </div>
                  {remainingTasks.length === 0 ? (
                    <p className="text-[#646464]">{tasks.length > 0 ? 'All scheduled tasks completed!' : 'Tasks will appear once the plan starts.'}</p>
                  ) : (
                    <ul className="space-y-1 text-[#404040]">
                      {remainingTasks.slice(0, 4).map((t) => (
                        <li key={t.id}>
                          {t.status === 'blocked' ? '⚠ [Blocked] ' : '○ '}
                          {t.title}
                        </li>
                      ))}
                    </ul>
                  )}
                </div>
              </div>

              {/* Milestones Strip */}
              {milestones.length > 0 && (
                <div className="space-y-2">
                  <div className="text-[11px] font-bold uppercase tracking-wider text-[#646464]">
                    Milestones ({detail.progress.completed_milestones}/{detail.progress.total_milestones} completed)
                  </div>
                  <div className="grid grid-cols-1 sm:grid-cols-3 gap-2.5">
                    {milestones.map((m) => (
                      <div key={m.id} className="p-3 rounded-xl bg-[#F8F7F2] border border-[#E3E1DC] flex items-center justify-between gap-2 text-xs">
                        <span className="font-bold text-[#171717] truncate">
                          {m.sequence_order}. {m.title}
                        </span>
                        <StatusBadge status={m.status} />
                      </div>
                    ))}
                  </div>
                </div>
              )}

              {/* Latest Freelancer Progress Notes */}
              {freelancerProgressNotes.length > 0 && (
                <div className="space-y-2">
                  <div className="text-[11px] font-bold uppercase tracking-wider text-[#646464]">
                    Latest Freelancer Progress Notes
                  </div>
                  <div className="space-y-1.5">
                    {freelancerProgressNotes.slice(0, 3).map((note) => (
                      <div key={note.id} className="p-3 rounded-xl bg-[#EEF2FF]/70 border border-[#4565EF]/30 text-xs text-[#171717]">
                        <div className="flex items-center justify-between gap-2 text-[11px] text-[#646464]">
                          <strong className="text-[#1E3A8A]">{note.author_name}</strong>
                          <span>{new Date(note.created_at).toLocaleString()}</span>
                        </div>
                        <p className="mt-1">{note.content}</p>
                      </div>
                    ))}
                  </div>
                </div>
              )}

              {/* Direct Action Shortcuts */}
              <div className="flex flex-wrap gap-2 pt-2 border-t border-[#E3E1DC]">
                <button
                  type="button"
                  onClick={() => handleNavigateSection('brief')}
                  className="px-4 py-2 rounded-full border border-[#171717] bg-white hover:bg-[#171717] hover:text-white text-xs font-bold cursor-pointer transition-colors"
                >
                  View Project Brief
                </button>
                <button
                  type="button"
                  onClick={openAlignAISection}
                  className="px-4 py-2 rounded-full border border-[#7C3AED] bg-[#F7EFFB] hover:bg-[#7C3AED] hover:text-white text-[#581C87] text-xs font-bold cursor-pointer transition-colors"
                >
                  {unresolvedAlignCount > 0 ? `Resolve Expectations (${unresolvedAlignCount})` : 'Expectation Twin (AlignAI)'}
                </button>
                <button
                  type="button"
                  onClick={() => handleNavigateSection('questions')}
                  className="px-4 py-2 rounded-full border border-[#E3E1DC] bg-[#F8F7F2] hover:border-[#171717] text-[#171717] text-xs font-bold cursor-pointer"
                >
                  Answer Questions ({openAndPendingQuestions.length})
                </button>
                <button
                  type="button"
                  onClick={() => handleNavigateSection('progress')}
                  className="px-4 py-2 rounded-full border border-[#E3E1DC] bg-[#F8F7F2] hover:border-[#171717] text-[#171717] text-xs font-bold cursor-pointer"
                >
                  Track Project &amp; Share Feedback
                </button>
              </div>
            </section>
          </div>
        )}

        {/* ===================================================================== */}
        {/* SECTION 2: QUESTIONS & EXPECTATIONS (Fixed Quick Answers + AlignAI)   */}
        {/* ===================================================================== */}
        {section === 'questions' && (
          <div className="space-y-6">
            <section id="portal-questions" className="editorial-card p-6 space-y-5">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <HelpCircle className="w-5 h-5 text-[#FF793E]" />
                  <h2 className="text-xl font-bold text-[#171717]">
                    Quick Decisions Needed From You ({openAndPendingQuestions.length})
                  </h2>
                </div>
                <span className="text-xs text-[#646464]">
                  Every answer saves immediately before project analysis updates.
                </span>
              </div>

              {openAndPendingQuestions.length === 0 ? (
                <div className="p-4 rounded-2xl bg-[#EBF9F0] border border-[#5AC484] text-sm text-[#14532D] flex items-center gap-2 font-semibold">
                  <CheckCircle2 className="w-5 h-5 text-[#15803D]" />
                  All current questions have been answered!
                </div>
              ) : (
                <div className="space-y-4">
                  {openAndPendingQuestions.map((q) => {
                    const qState = questionStates[q.id];
                    const isBusy = qState?.phase === 'saving' || qState?.phase === 'updating_analysis';
                    const showYesNo = shouldShowYesNoButtons(q);
                    const latestAns = q.answers && q.answers.length > 0 ? q.answers[q.answers.length - 1] : null;
                    const activeSelection = qState?.selectedOption || latestAns?.answer_text;

                    return (
                      <div key={q.id} className="p-5 rounded-2xl border border-[#E3E1DC] bg-[#F8F7F2] space-y-3.5">
                        <div className="flex flex-wrap items-start justify-between gap-2">
                          <div className="font-bold text-base text-[#171717]">{q.simple_question}</div>
                          {q.status === 'pending' && (
                            <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full bg-[#FEF9E7] border border-[#FFC83D] text-[#78350F] text-[11px] font-bold">
                              <Clock className="w-3 h-3" /> Pending — undecided
                            </span>
                          )}
                        </div>
                        <p className="text-xs text-[#646464]">
                          <strong>Why we ask:</strong> {q.reason}
                        </p>

                        {/* Quick-Answer Option Chips */}
                        <div className="flex flex-wrap gap-2">
                          {(q.suggested_options || [])
                            .filter((opt) => !/^not sure|^decide later/i.test(opt.trim()))
                            .slice(0, 4)
                            .map((opt) => {
                              const isSelected = activeSelection === opt;
                              return (
                                <button
                                  key={opt}
                                  type="button"
                                  disabled={isBusy}
                                  aria-pressed={isSelected}
                                  onClick={() => submitAnswer(q.id, 'custom', opt)}
                                  className={`px-3.5 py-1.5 rounded-full border text-xs font-bold transition-all cursor-pointer disabled:opacity-50 ${
                                    isSelected
                                      ? 'bg-[#4565EF] border-[#4565EF] text-white shadow-sm'
                                      : 'border-[#4565EF] bg-white hover:bg-[#EEF2FF] text-[#1E3A8A]'
                                  }`}
                                >
                                  {isSelected ? '✓ ' : ''}
                                  {opt}
                                </button>
                              );
                            })}

                          {showYesNo && (
                            <>
                              <button
                                type="button"
                                disabled={isBusy}
                                aria-pressed={activeSelection === 'Yes'}
                                onClick={() => submitAnswer(q.id, 'yes', 'Yes')}
                                className={`px-3.5 py-1.5 rounded-full border text-xs font-bold transition-all cursor-pointer disabled:opacity-50 ${
                                  activeSelection === 'Yes'
                                    ? 'bg-[#15803D] border-[#15803D] text-white'
                                    : 'border-[#5AC484] bg-white hover:bg-[#EBF9F0] text-[#14532D]'
                                }`}
                              >
                                {activeSelection === 'Yes' ? '✓ ' : ''}Yes
                              </button>
                              <button
                                type="button"
                                disabled={isBusy}
                                aria-pressed={activeSelection === 'No'}
                                onClick={() => submitAnswer(q.id, 'no', 'No')}
                                className={`px-3.5 py-1.5 rounded-full border text-xs font-bold transition-all cursor-pointer disabled:opacity-50 ${
                                  activeSelection === 'No'
                                    ? 'bg-[#DC2626] border-[#DC2626] text-white'
                                    : 'border-[#FCA5A5] bg-white hover:bg-[#FEF2F2] text-[#991B1B]'
                                }`}
                              >
                                {activeSelection === 'No' ? '✓ ' : ''}No
                              </button>
                            </>
                          )}

                          <button
                            type="button"
                            disabled={isBusy}
                            aria-pressed={activeSelection === 'Not sure — please recommend'}
                            onClick={() => submitAnswer(q.id, 'not_sure', 'Not sure — please recommend')}
                            className={`px-3.5 py-1.5 rounded-full border text-xs font-semibold transition-all cursor-pointer disabled:opacity-50 ${
                              activeSelection === 'Not sure — please recommend'
                                ? 'bg-[#FFC83D] border-[#171717] text-[#171717]'
                                : 'border-[#E3E1DC] bg-white hover:bg-[#F0EFEA] text-[#404040]'
                            }`}
                          >
                            Not sure
                          </button>
                          <button
                            type="button"
                            disabled={isBusy}
                            aria-pressed={activeSelection === 'To be decided later'}
                            onClick={() => submitAnswer(q.id, 'decide_later', 'To be decided later')}
                            className={`px-3.5 py-1.5 rounded-full border text-xs font-semibold transition-all cursor-pointer disabled:opacity-50 ${
                              activeSelection === 'To be decided later'
                                ? 'bg-[#FFC83D] border-[#171717] text-[#171717]'
                                : 'border-[#E3E1DC] bg-white hover:bg-[#F0EFEA] text-[#646464]'
                            }`}
                          >
                            Decide later
                          </button>
                        </div>

                        {/* Custom Answer Box */}
                        <div className="flex gap-2">
                          <input
                            type="text"
                            disabled={isBusy}
                            value={customAnswers[q.id] || ''}
                            onChange={(e) => setCustomAnswers((p) => ({ ...p, [q.id]: e.target.value }))}
                            placeholder="Or type your own answer..."
                            className="flex-1 rounded-xl border border-[#E3E1DC] bg-white px-3.5 py-2 text-sm"
                          />
                          <button
                            type="button"
                            disabled={isBusy || !customAnswers[q.id]?.trim()}
                            onClick={() => submitAnswer(q.id, 'custom')}
                            className="px-5 py-2 rounded-full bg-[#171717] hover:bg-[#4565EF] disabled:opacity-50 text-white text-xs font-bold cursor-pointer"
                          >
                            {isBusy ? 'Saving...' : 'Submit Answer'}
                          </button>
                        </div>

                        {/* Explicit Per-Question Status / Retry Feedback */}
                        {qState && (
                          <div
                            role={qState.phase === 'error' || qState.phase === 'analysis_failed' ? 'alert' : 'status'}
                            className={`p-3 rounded-xl border text-xs font-semibold flex flex-wrap items-center justify-between gap-2 ${
                              qState.phase === 'error'
                                ? 'bg-[#FEF2F2] border-[#FCA5A5] text-[#991B1B]'
                                : qState.phase === 'analysis_failed'
                                ? 'bg-[#FEF9E7] border-[#FFC83D] text-[#78350F]'
                                : qState.phase === 'analysis_updated' || qState.phase === 'saved'
                                ? 'bg-[#EBF9F0] border-[#5AC484] text-[#14532D]'
                                : qState.phase === 'pending_saved'
                                ? 'bg-[#FEF9E7] border-[#FFC83D] text-[#78350F]'
                                : 'bg-[#EEF2FF] border-[#4565EF]/40 text-[#1E3A8A]'
                            }`}
                          >
                            <span className="inline-flex items-center gap-1.5">
                              {isBusy && <Loader2 className="w-3.5 h-3.5 animate-spin" />}
                              {qState.message}
                            </span>
                            {qState.phase === 'analysis_failed' && (
                              <button
                                type="button"
                                onClick={() => handleRetryAnalysis(q.id)}
                                className="inline-flex items-center gap-1 px-3 py-1 rounded-full bg-[#171717] text-white text-[11px] font-bold cursor-pointer"
                              >
                                <RefreshCw className="w-3 h-3" /> Retry Analysis
                              </button>
                            )}
                          </div>
                        )}
                      </div>
                    );
                  })}
                </div>
              )}

              {/* Already Answered History */}
              {answeredQuestions.length > 0 && (
                <div className="pt-4 border-t border-[#E3E1DC] space-y-2.5">
                  <h3 className="text-xs font-bold uppercase tracking-wider text-[#14532D]">
                    Already Answered ({answeredQuestions.length})
                  </h3>
                  <div className="space-y-2">
                    {answeredQuestions.map((q) => {
                      const latest = q.answers && q.answers.length > 0 ? q.answers[q.answers.length - 1] : null;
                      return (
                        <div key={q.id} className="p-3.5 rounded-2xl bg-[#EBF9F0]/70 border border-[#5AC484]/60 text-xs space-y-1">
                          <div className="font-bold text-[#171717]">{q.simple_question}</div>
                          {latest && (
                            <div className="text-[#14532D]">
                              <strong>Your answer:</strong> {latest.answer_text}
                            </div>
                          )}
                        </div>
                      );
                    })}
                  </div>
                </div>
              )}
            </section>

            {/* Supporting Materials — Customer can upload screenshots, docs, audio, URLs, or notes */}
            {id && (
              <section id="portal-supporting-materials">
                <SupportingMaterialsPanel
                  mode="project"
                  projectId={id}
                  existingSources={detail.sources}
                  currentUserId={user?.id}
                  currentUserRole="customer"
                  onProjectSourcesUpdated={() => void loadPortal()}
                  onRunAnalysis={handleCustomerReanalyse}
                  analyzing={busyAction === 'analyse'}
                  compact
                />
              </section>
            )}

            {/* AlignAI Expectation Twin & Neutral Scope Mediator */}
            {id && (
              <section id="portal-alignai">
                <AlignAIPanel projectId={id} onUpdated={() => void loadPortal()} />
              </section>
            )}

            {/* BriefDNA Living Project Knowledge Graph (Customer Authorized View) */}
            {id && (
              <section id="portal-briefdna">
                <BriefDNAPanel
                  projectId={id}
                  viewerRole="customer"
                  onGraphUpdated={() => void loadPortal(true)}
                />
              </section>
            )}
          </div>
        )}

        {/* ===================================================================== */}
        {/* SECTION 3: APPROVE PROJECT BRIEF                                      */}
        {/* ===================================================================== */}
        {section === 'brief' && (
          <div id="portal-brief" className="space-y-6">
            {latestBrief && (
              <div className="editorial-card p-6 space-y-4">
                <div className="flex flex-wrap items-center justify-between gap-4">
                  <div className="space-y-1">
                    <div className="flex flex-wrap items-center gap-2.5">
                      <h2 className="text-xl font-bold text-[#171717]">{latestBrief.label}</h2>
                      <span className={`inline-flex px-3 py-1 rounded-full border text-xs font-bold ${latestStageBadge.classes}`}>
                        {latestStageBadge.label}
                      </span>
                    </div>
                    <p className="text-xs text-[#646464]">
                      Freelancer: <strong>{freelancerApprovedLatest ? 'Approved ✓' : 'Pending'}</strong> ·
                      You (Customer): <strong>{customerApprovedLatest ? 'Approved ✓' : 'Pending'}</strong>
                    </p>
                    <p className="text-[11px] font-mono text-[#646464]">
                      Shared Version: v{latestBrief.version_number} · Content Hash: {latestBrief.content_hash.slice(0, 16)}… · Approvals: {latestBrief.approvals.length}/2
                    </p>
                    {latestBriefStage === 'awaiting_customer_approval' && (
                      <p className="text-xs font-bold text-[#78350F] bg-[#FEF9E7] border border-[#FFC83D] px-3 py-1.5 rounded-xl inline-block">
                        Freelancer approved. Awaiting customer approval.
                      </p>
                    )}
                  </div>

                  <div>
                    {latestBriefStage === 'mutually_approved' ? (
                      <span className="inline-flex items-center gap-1.5 px-4 py-2.5 rounded-full bg-[#EBF9F0] border-2 border-[#5AC484] text-[#14532D] text-xs font-bold">
                        <CheckCircle2 className="w-4 h-4 text-[#15803D]" />
                        Mutually approved — ready for execution.
                      </span>
                    ) : customerApprovedLatest ? (
                      <span className="inline-flex items-center gap-1.5 px-4 py-2.5 rounded-full bg-[#EEF2FF] border border-[#4565EF]/50 text-[#1E3A8A] text-xs font-bold">
                        <ShieldCheck className="w-4 h-4" />
                        Customer approved. Awaiting freelancer approval.
                      </span>
                    ) : latestBriefStage === 'superseded' ? (
                      <span className="px-4 py-2 rounded-full bg-[#F0EFEA] text-[#646464] text-xs font-bold">Superseded</span>
                    ) : (
                      <button
                        type="button"
                        disabled={busyAction === `approve-brief:${latestBrief.id}`}
                        onClick={() => handleApproveBrief(latestBrief.id, latestBrief.content_hash)}
                        className="inline-flex items-center gap-1.5 px-6 py-2.5 rounded-full bg-[#15803D] hover:bg-[#14532D] disabled:opacity-50 text-white text-xs font-bold cursor-pointer transition-colors"
                      >
                        {busyAction === `approve-brief:${latestBrief.id}` ? (
                          <Loader2 className="w-4 h-4 animate-spin" />
                        ) : (
                          <ShieldCheck className="w-4 h-4" />
                        )}
                        {busyAction === `approve-brief:${latestBrief.id}`
                          ? 'Recording Approval...'
                          : `Approve Draft v${latestBrief.version_number}`}
                      </button>
                    )}
                  </div>
                </div>

                {briefFeedback && (
                  <div
                    role={briefFeedback.kind === 'error' ? 'alert' : 'status'}
                    className={`p-3.5 rounded-2xl border text-xs font-semibold ${
                      briefFeedback.kind === 'error'
                        ? 'bg-[#FEF2F2] border-[#FCA5A5] text-[#991B1B]'
                        : 'bg-[#EBF9F0] border-[#5AC484] text-[#14532D]'
                    }`}
                  >
                    {briefFeedback.message}
                  </div>
                )}

                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 flex-1 text-xs">
                    {[
                      { label: 'Deadline', val: latestBrief.content_json?.deadline || 'To be confirmed' },
                      { label: 'Budget', val: latestBrief.content_json?.budget || 'To be confirmed' },
                      { label: 'Responsibilities', val: latestBrief.content_json?.responsibilities || 'To be confirmed' },
                      { label: 'Acceptance', val: latestBrief.content_json?.acceptance_criteria || 'To be confirmed' },
                    ].map((kv) => (
                      <div key={kv.label} className="p-2.5 rounded-xl bg-[#F8F7F2] border border-[#E3E1DC]">
                        <div className="text-[10px] font-bold uppercase text-[#646464]">{kv.label}</div>
                        <div className="font-semibold text-[#171717] truncate mt-0.5">{kv.val}</div>
                      </div>
                    ))}
                  </div>
                  <button
                    type="button"
                    onClick={async () => {
                      await navigator.clipboard.writeText(latestBrief.markdown_text);
                      setCopiedBrief(true);
                      setTimeout(() => setCopiedBrief(false), 2000);
                    }}
                    className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-full border border-[#171717] bg-white hover:bg-[#171717] hover:text-white text-xs font-bold text-[#171717] cursor-pointer transition-colors"
                  >
                    {copiedBrief ? <Check className="w-3.5 h-3.5 text-[#5AC484]" /> : <Copy className="w-3.5 h-3.5" />}
                    {copiedBrief ? 'Copied Brief' : 'Copy Brief'}
                  </button>
                </div>

                <div className="p-5 rounded-2xl bg-[#F8F7F2] border border-[#E3E1DC] whitespace-pre-wrap text-sm text-[#171717] leading-relaxed max-h-[420px] overflow-y-auto">
                  {latestBrief.markdown_text}
                </div>

                {/* Shared Brief Version History */}
                {detail.briefs.length > 0 && (
                  <div className="pt-3 border-t border-[#E3E1DC] space-y-2">
                    <h3 className="text-xs font-bold uppercase tracking-wider text-[#646464]">
                      Brief Version History ({detail.briefs.length})
                    </h3>
                    <div className="space-y-1.5">
                      {detail.briefs.map((bv) => {
                        const st = formatBriefStageBadge(deriveBriefApprovalStage(bv));
                        return (
                          <div
                            key={bv.id}
                            className="p-3 rounded-xl border border-[#E3E1DC] bg-[#F8F7F2] flex flex-wrap items-center justify-between gap-2 text-xs"
                          >
                            <div className="flex flex-wrap items-center gap-2">
                              <span className="font-bold text-[#171717]">{bv.label}</span>
                              <span className={`px-2 py-0.5 rounded-full border text-[11px] font-bold ${st.classes}`}>
                                {st.label}
                              </span>
                            </div>
                            <span className="font-mono text-[#646464]">
                              Approvals: {bv.approvals.map((a) => a.user_role).join(' + ') || 'None'} · Hash {bv.content_hash.slice(0, 10)}
                            </span>
                          </div>
                        );
                      })}
                    </div>
                  </div>
                )}
              </div>
            )}

            {/* Plain-Language Scope Breakdown */}
            <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
              <div className="editorial-card p-6 space-y-3">
                <h3 className="text-base font-bold text-[#14532D]">Included in Your Project ({confirmed.length})</h3>
                <ul className="space-y-2">
                  {confirmed.map((r) => (
                    <li key={r.id} className="p-3.5 rounded-2xl bg-[#EBF9F0] border border-[#5AC484] text-sm">
                      <div className="font-bold text-[#171717]">{r.title}</div>
                      {r.source_quote && <div className="text-xs text-[#14532D] mt-0.5">&ldquo;{r.source_quote}&rdquo;</div>}
                    </li>
                  ))}
                </ul>
              </div>

              <div className="editorial-card p-6 space-y-4">
                {exclusions.length > 0 && (
                  <div className="space-y-2">
                    <h3 className="text-base font-bold text-[#581C87]">Explicitly Excluded ({exclusions.length})</h3>
                    <ul className="space-y-1.5 text-xs text-[#581C87]">
                      {exclusions.map((r) => (
                        <li key={r.id} className="p-3 rounded-xl bg-[#F7EFFB] border border-[#C287D8]">
                          <strong>{r.title}</strong>
                        </li>
                      ))}
                    </ul>
                  </div>
                )}

                <div className="space-y-2">
                  <h3 className="text-base font-bold text-[#78350F]">Still Being Clarified ({unclear.length})</h3>
                  {unclear.length === 0 ? (
                    <p className="text-xs text-[#646464]">Everything currently listed is clear.</p>
                  ) : (
                    <ul className="space-y-1.5 text-xs text-[#78350F]">
                      {unclear.map((r) => (
                        <li key={r.id} className="p-3 rounded-xl bg-[#FEF9E7] border border-[#FFC83D]">
                          <strong>{r.title}:</strong> {r.uncertainty_reason || r.description}
                        </li>
                      ))}
                    </ul>
                  )}
                </div>
              </div>
            </div>

            {/* Scope Simulator (Customer What-If Impact Sandbox) */}
            {id && (
              <section id="portal-simulator">
                <ScopeSimulatorPanel
                  projectId={id}
                  viewerRole="customer"
                  tasks={tasks}
                  onSubmittedForApproval={() => void loadPortal()}
                />
              </section>
            )}
          </div>
        )}

        {/* ===================================================================== */}
        {/* SECTION 4: PROGRESS & FEEDBACK                                        */}
        {/* ===================================================================== */}
        {section === 'progress' && (
          <div className="space-y-6">
            {/* Real Progress Tracker */}
            <section className="editorial-card p-6 space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <h2 className="text-xl font-bold text-[#171717]">Project Progress</h2>
                  <p className="text-xs text-[#646464] mt-0.5">{detail.progress.progress_summary}</p>
                </div>
                <div className="text-3xl font-extrabold text-[#15803D]" style={{ fontFamily: 'var(--font-display)' }}>
                  {Math.round(detail.progress.execution_progress_pct)}%
                </div>
              </div>
              <div className="w-full h-3.5 bg-[#F0EFEA] rounded-full overflow-hidden border border-[#E3E1DC]">
                <div
                  className="h-full bg-[#5AC484] rounded-full transition-all"
                  style={{ width: `${detail.progress.execution_progress_pct}%` }}
                />
              </div>

              {milestones.length > 0 && (
                <div className="grid grid-cols-1 md:grid-cols-3 gap-3 pt-2">
                  {milestones.map((m) => (
                    <div key={m.id} className="p-4 rounded-2xl border border-[#E3E1DC] bg-[#F8F7F2] text-xs space-y-1">
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-bold text-[#171717]">
                          {m.sequence_order}. {m.title}
                        </span>
                        <StatusBadge status={m.status} />
                      </div>
                      {m.description && <p className="text-[#646464]">{m.description}</p>}
                    </div>
                  ))}
                </div>
              )}

              {tasks.length > 0 && (
                <div className="space-y-2 pt-2">
                  <h3 className="text-xs font-bold uppercase tracking-wider text-[#646464]">
                    Tasks ({detail.progress.completed_tasks}/{detail.progress.total_tasks} completed)
                  </h3>
                  <div className="space-y-2">
                    {tasks.map((t) => (
                      <div key={t.id} className="p-3.5 rounded-2xl border border-[#E3E1DC] bg-white flex flex-wrap items-center justify-between gap-2 text-xs">
                        <div>
                          <div className="font-bold text-[#171717]">{t.title}</div>
                          {t.description && <div className="text-[#646464] mt-0.5">{t.description}</div>}
                        </div>
                        <StatusBadge status={t.status} />
                      </div>
                    ))}
                  </div>
                </div>
              )}
            </section>

            {progressFeedback && (
              <div
                role={progressFeedback.kind === 'error' ? 'alert' : 'status'}
                className={`p-3.5 rounded-2xl border text-xs font-semibold ${
                  progressFeedback.kind === 'error'
                    ? 'bg-[#FEF2F2] border-[#FCA5A5] text-[#991B1B]'
                    : 'bg-[#EBF9F0] border-[#5AC484] text-[#14532D]'
                }`}
              >
                {progressFeedback.message}
              </div>
            )}

            {/* Feedback + Scope Change + BriefAI */}
            <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
              <form onSubmit={handleSubmitFeedback} className="editorial-card p-6 space-y-3">
                <h3 className="text-base font-bold text-[#171717] flex items-center gap-2">
                  <MessageSquare className="w-4 h-4 text-[#4565EF]" />
                  Share Feedback &amp; Updates
                </h3>
                <textarea
                  rows={3}
                  value={feedbackText}
                  onChange={(e) => setFeedbackText(e.target.value)}
                  placeholder="Share feedback or ask your freelancer a question..."
                  className="w-full rounded-xl border border-[#E3E1DC] bg-[#F8F7F2] focus:bg-white p-3 text-sm"
                />
                <button
                  type="submit"
                  disabled={busyAction === 'feedback' || !feedbackText.trim()}
                  className="px-5 py-2 rounded-full bg-[#171717] hover:bg-[#4565EF] disabled:opacity-50 text-white text-xs font-bold cursor-pointer"
                >
                  {busyAction === 'feedback' ? 'Posting...' : 'Post Feedback'}
                </button>

                {comments.length > 0 && (
                  <div className="space-y-2 pt-3 border-t border-[#E3E1DC] max-h-56 overflow-y-auto">
                    {comments.map((c) => (
                      <div key={c.id} className="p-3 rounded-xl bg-[#F8F7F2] border border-[#E3E1DC] text-xs">
                        <div className="font-bold text-[#171717]">
                          {c.author_name} ({c.author_role})
                        </div>
                        <p className="text-[#404040] mt-0.5">{c.content}</p>
                      </div>
                    ))}
                  </div>
                )}
              </form>

              <div className="space-y-6">
                <form onSubmit={handleSubmitChange} className="editorial-card p-6 space-y-3">
                  <h3 className="text-base font-bold text-[#171717] flex items-center gap-2">
                    <GitPullRequest className="w-4 h-4 text-[#FF793E]" />
                    Request a Scope Change
                  </h3>
                  <textarea
                    rows={2}
                    value={changeText}
                    onChange={(e) => setChangeText(e.target.value)}
                    placeholder="Describe any new addition or change you want to request..."
                    className="w-full rounded-xl border border-[#E3E1DC] bg-[#F8F7F2] focus:bg-white p-3 text-sm"
                  />
                  <button
                    type="submit"
                    disabled={busyAction === 'change' || !changeText.trim()}
                    className="px-5 py-2 rounded-full bg-[#4565EF] hover:bg-[#3251DB] disabled:opacity-50 text-white text-xs font-bold cursor-pointer"
                  >
                    {busyAction === 'change' ? 'Submitting...' : 'Submit Change Request'}
                  </button>
                  {changes.length > 0 && (
                    <div className="space-y-1.5 pt-2 border-t border-[#E3E1DC]">
                      {changes.map((ch) => (
                        <div key={ch.id} className="p-2.5 rounded-xl bg-[#F8F7F2] border border-[#E3E1DC] text-xs flex items-center justify-between gap-2">
                          <span className="font-semibold text-[#171717]">{ch.request_text}</span>
                          <StatusBadge status={ch.status} />
                        </div>
                      ))}
                    </div>
                  )}
                </form>

                <form onSubmit={handleAskAssistant} className="editorial-card p-6 space-y-3">
                  <h3 className="text-base font-bold text-[#171717] flex items-center gap-2">
                    <Bot className="w-4 h-4 text-[#4565EF]" />
                    Ask BriefAI About This Project
                  </h3>
                  <div className="flex gap-2">
                    <input
                      type="text"
                      value={assistantQ}
                      onChange={(e) => setAssistantQ(e.target.value)}
                      placeholder="Ask about scope, milestones, or approved deliverables..."
                      className="flex-1 rounded-xl border border-[#E3E1DC] bg-[#F8F7F2] focus:bg-white px-3 py-2 text-sm"
                    />
                    <button
                      type="submit"
                      disabled={busyAction === 'assistant' || !assistantQ.trim()}
                      className="px-4 py-2 rounded-full bg-[#171717] hover:bg-[#4565EF] disabled:opacity-50 text-white text-xs font-bold cursor-pointer"
                    >
                      {busyAction === 'assistant' ? 'Asking...' : 'Ask'}
                    </button>
                  </div>
                  {assistantReply && (
                    <div className="p-3.5 rounded-xl bg-[#EEF2FF] border border-[#4565EF]/40 text-xs text-[#1E3A8A] whitespace-pre-wrap">
                      {assistantReply}
                    </div>
                  )}
                </form>
              </div>
            </div>

            {/* DoneProof Delivery Verification & Explicit Customer Final Acceptance */}
            {id && (
              <section id="portal-doneproof">
                <DoneProofPanel
                  projectId={id}
                  viewerRole="customer"
                  onAcceptanceUpdated={() => void loadPortal()}
                />
              </section>
            )}
          </div>
        )}
      </main>
    </div>
  );
}

export default CustomerPortalPage;
