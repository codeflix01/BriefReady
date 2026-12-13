import React, { useEffect, useRef, useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import {
  ArrowLeft,
  RefreshCw,
  Copy,
  Check,
  Link2,
  ShieldCheck,
  Sparkles,
  CheckCircle2,
  Plus,
  MessageSquare,
  GitPullRequest,
  Bot,
  Loader2,
  Lock,
  Trash2,
  LayoutDashboard,
  FileSearch,
  Scale,
  ListChecks,
  Users,
  AlertTriangle,
  Clock,
  Activity,
  TrendingUp,
} from 'lucide-react';
import { Navbar } from '../components/Navbar';
import { EvidenceCanvas } from '../components/EvidenceCanvas';
import { ReadinessPanel } from '../components/ReadinessPanel';
import { BriefEditor } from '../components/BriefEditor';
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
  formatActivityLabel,
  formatBriefStageBadge,
} from '../utils/questionHelpers';
import type {
  ChangeRequestItem,
  CommentItem,
  InvitationItem,
  MilestoneItem,
  ProjectDetail,
  RequirementItem,
  TaskItem,
} from '../types/api';

type MainSection = 'overview' | 'requirements' | 'alignment' | 'execution' | 'collaboration';
type ReqSubTab = 'evidencetrace' | 'questions' | 'sources' | 'briefdna';
type AlignSubTab = 'brief' | 'alignai' | 'simulator';
type ExecSubTab = 'plan' | 'doneproof';
type CollabSubTab = 'invite' | 'comments' | 'changes' | 'assistant';

interface ActionFeedback {
  kind: 'success' | 'error' | 'info';
  message: string;
}

export function ProjectWorkspacePage() {
  const { id } = useParams<{ id: string }>();
  const navigate = useNavigate();
  const { user, loading: authLoading } = useAuth();

  const [section, setSection] = useState<MainSection>('overview');
  const [reqSubTab, setReqSubTab] = useState<ReqSubTab>('evidencetrace');
  const [questionFilter, setQuestionFilter] = useState<'all' | 'open' | 'pending' | 'answered' | 'high' | 'medium' | 'low'>('all');
  const [alignSubTab, setAlignSubTab] = useState<AlignSubTab>('brief');
  const [execSubTab, setExecSubTab] = useState<ExecSubTab>('plan');
  const [collabSubTab, setCollabSubTab] = useState<CollabSubTab>('invite');

  const [detail, setDetail] = useState<ProjectDetail | null>(null);
  const [tasks, setTasks] = useState<TaskItem[]>([]);
  const [milestones, setMilestones] = useState<MilestoneItem[]>([]);
  const [comments, setComments] = useState<CommentItem[]>([]);
  const [changes, setChanges] = useState<ChangeRequestItem[]>([]);
  const [invitations, setInvitations] = useState<InvitationItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [selectedReqId, setSelectedReqId] = useState<string | null>(null);
  const [lastSyncedAt, setLastSyncedAt] = useState<Date | null>(null);
  const syncInFlightRef = useRef(false);
  const syncSeqRef = useRef(0);

  // Scoped per-action loading & feedback states (avoid freezing whole workspace!)
  const [busyAction, setBusyAction] = useState<string | null>(null);
  const [briefFeedback, setBriefFeedback] = useState<ActionFeedback | null>(null);
  const [execFeedback, setExecFeedback] = useState<ActionFeedback | null>(null);
  const [reqFeedback, setReqFeedback] = useState<ActionFeedback | null>(null);
  const [collabFeedback, setCollabFeedback] = useState<ActionFeedback | null>(null);
  const [questionStatusMap, setQuestionStatusMap] = useState<
    Record<string, { state: 'saving' | 'saved' | 'reanalysing' | 'updated' | 'error'; text: string; retryable?: boolean }>
  >({});

  // Sub-forms
  const [inviteEmail, setInviteEmail] = useState('');
  const [inviteName, setInviteName] = useState('');
  const [invitePasscode, setInvitePasscode] = useState('');
  const [latestInviteUrl, setLatestInviteUrl] = useState<string | null>(null);
  const [copiedInvite, setCopiedInvite] = useState(false);

  const [newTaskTitle, setNewTaskTitle] = useState('');
  const [newTaskDesc, setNewTaskDesc] = useState('');
  const [newTaskMs, setNewTaskMs] = useState('');
  const [taskNotes, setTaskNotes] = useState<Record<string, string>>({});

  const [commentText, setCommentText] = useState('');
  const [commentType, setCommentType] = useState<'comment' | 'private_note'>('comment');

  const [assistantQ, setAssistantQ] = useState('');
  const [assistantHistory, setAssistantHistory] = useState<
    Array<{ q: string; a: string; sources: Array<{ type: string; snippet: string }> }>
  >([]);
  const [qAnswers, setQAnswers] = useState<Record<string, string>>({});

  const loadAll = async (silent = false) => {
    if (!id) return;
    if (silent && syncInFlightRef.current) return;
    syncInFlightRef.current = true;
    const seq = ++syncSeqRef.current;
    try {
      const det = await api.getProject(id);
      if (seq < syncSeqRef.current) return;
      if (det.project.my_role === 'customer') {
        navigate(`/portal/${id}`, { replace: true });
        return;
      }
      const [tks, mss, cms, chs, invs] = await Promise.all([
        api.listTasks(id),
        api.listMilestones(id),
        api.listComments(id),
        api.listChanges(id),
        api.listInvitations(id).catch(() => [] as InvitationItem[]),
      ]);
      // Drop stale responses so an earlier silent poll NEVER overwrites a newer mutation!
      if (seq < syncSeqRef.current) return;
      setDetail(det);
      setTasks(tks);
      setMilestones(mss);
      setComments(cms);
      setChanges(chs);
      setInvitations(invs);
      setLoadError(null);
      setLastSyncedAt(new Date());
      if (!selectedReqId && det.requirements.length > 0) {
        setSelectedReqId(det.requirements[0].id);
      }
      if (!inviteEmail && det.project.customer_email) {
        setInviteEmail(det.project.customer_email);
      }
      if (!inviteName && det.project.customer_name) {
        setInviteName(det.project.customer_name);
      }
    } catch (err) {
      if (!silent) {
        setLoadError(err instanceof Error ? err.message : 'Failed to load project.');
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
      if (user.role === 'customer') {
        navigate(`/portal/${id}`, { replace: true });
        return;
      }
      setDetail(null);
      setTasks([]);
      setInvitations([]);
      const pendingNotice = sessionStorage.getItem(`briefready_upload_notice_${id}`);
      if (pendingNotice) {
        setReqFeedback({ kind: 'error', message: pendingNotice });
        sessionStorage.removeItem(`briefready_upload_notice_${id}`);
      }
      void loadAll();
    }
  }, [user?.id, user?.role, authLoading, id]);

  // Lightweight authenticated auto-sync polling (3s cadence, pauses when tab hidden, never disrupts unsaved inputs or drafts)
  useEffect(() => {
    if (!user || !id) return;
    const tick = () => {
      if (typeof document !== 'undefined' && document.hidden) return;
      void loadAll(true);
    };
    const timer = window.setInterval(tick, 3000);
    const onVis = () => {
      if (!document.hidden) void loadAll(true);
    };
    document.addEventListener('visibilitychange', onVis);
    window.addEventListener('focus', onVis);
    return () => {
      window.clearInterval(timer);
      document.removeEventListener('visibilitychange', onVis);
      window.removeEventListener('focus', onVis);
    };
  }, [user, id]);

  const handleRerunAnalysis = async () => {
    if (!id) return;
    setBusyAction('analyse');
    setReqFeedback({ kind: 'info', message: 'Updating project analysis...' });
    try {
      await api.analyseProject(id);
      await loadAll();
      setReqFeedback({ kind: 'success', message: 'Project analysis and readiness updated.' });
    } catch (err) {
      setReqFeedback({
        kind: 'error',
        message: err instanceof Error ? err.message : 'Could not update project analysis. Please retry.',
      });
    } finally {
      setBusyAction(null);
    }
  };

  const handleReqStatusUpdate = async (req: RequirementItem, newStatus: 'confirmed' | 'unclear' | 'rejected') => {
    setBusyAction(`req:${req.id}`);
    setReqFeedback(null);
    try {
      await api.updateRequirement(req.id, { status: newStatus });
      await loadAll();
      setReqFeedback({ kind: 'success', message: `Requirement "${req.title}" marked ${newStatus}.` });
    } catch (err) {
      setReqFeedback({
        kind: 'error',
        message: err instanceof Error ? err.message : 'Could not update requirement status.',
      });
    } finally {
      setBusyAction(null);
    }
  };

  const handleAnswerQuestion = async (
    qId: string,
    answerTextOverride?: string,
    answerTypeOverride: 'custom' | 'not_sure' | 'decide_later' = 'custom'
  ) => {
    if (!id) return;
    const text = (answerTextOverride ?? qAnswers[qId] ?? '').trim();
    if (!text) return;
    setQuestionStatusMap((prev) => ({ ...prev, [qId]: { state: 'saving', text: 'Saving answer...' } }));
    try {
      await api.answerQuestion(qId, { answer_type: answerTypeOverride, answer_text: text, rerun_analysis: false });
      setQAnswers((prev) => ({ ...prev, [qId]: '' }));
      if (answerTypeOverride === 'not_sure' || answerTypeOverride === 'decide_later') {
        await loadAll();
        setQuestionStatusMap((prev) => ({
          ...prev,
          [qId]: { state: 'saved', text: 'Answer saved · Marked undecided (not treated as confirmed)' },
        }));
        return;
      }
      setQuestionStatusMap((prev) => ({ ...prev, [qId]: { state: 'reanalysing', text: 'Answer saved · Updating project analysis...' } }));
      try {
        await api.analyseProject(id);
        await loadAll();
        setQuestionStatusMap((prev) => ({ ...prev, [qId]: { state: 'updated', text: 'Answer saved · Analysis updated' } }));
      } catch {
        await loadAll();
        setQuestionStatusMap((prev) => ({
          ...prev,
          [qId]: { state: 'error', text: 'Answer saved · Analysis update failed — retry available', retryable: true },
        }));
      }
    } catch (err) {
      setQuestionStatusMap((prev) => ({
        ...prev,
        [qId]: { state: 'error', text: err instanceof Error ? err.message : 'Could not save answer.' },
      }));
    }
  };

  const handleSaveBrief = async (briefId: string, md: string) => {
    setBusyAction(`save-brief:${briefId}`);
    setBriefFeedback(null);
    try {
      const updated = await api.updateBrief(briefId, { markdown_text: md });
      await loadAll();
      if (updated.stale_approvals_invalidated && updated.stale_approvals_invalidated > 0) {
        setBriefFeedback({
          kind: 'info',
          message: 'Brief changes saved. Previous single-party approval was cleared so both parties approve the updated text.',
        });
      } else {
        setBriefFeedback({ kind: 'success', message: `Saved changes to ${updated.label}.` });
      }
    } catch (err) {
      setBriefFeedback({
        kind: 'error',
        message: err instanceof Error ? err.message : 'Could not save brief changes.',
      });
    } finally {
      setBusyAction(null);
    }
  };

  const handleApproveBrief = async (briefId: string, expectedHash: string) => {
    setBusyAction(`approve-brief:${briefId}`);
    setBriefFeedback(null);
    // Advance sync sequence so no earlier in-flight background poll can overwrite this approval!
    syncSeqRef.current += 1;
    try {
      const res = await api.approveBrief(briefId, 'Approved by freelancer', expectedHash);
      // Immediately reflect persisted approval response in local state before full refresh
      setDetail((prev) => {
        if (!prev) return prev;
        const updatedBriefs = prev.briefs.map((b) => (b.id === res.id ? { ...b, ...res } : b));
        return { ...prev, briefs: updatedBriefs };
      });
      await loadAll();
      const stage = deriveBriefApprovalStage(res);
      const msg =
        res.message ||
        (stage === 'mutually_approved'
          ? 'Mutually approved — ready for execution.'
          : 'Freelancer approved. Awaiting customer approval.');
      setBriefFeedback({ kind: 'success', message: msg });
    } catch (err) {
      // If brief changed concurrently (409), refresh immediately so latest version & hash are shown
      await loadAll();
      setBriefFeedback({
        kind: 'error',
        message: err instanceof Error ? err.message : 'Could not record freelancer approval. Please review the latest draft and retry.',
      });
    } finally {
      setBusyAction(null);
    }
  };

  const handleGeneratePlan = async () => {
    if (!id) return;
    setBusyAction('generate-plan');
    setExecFeedback({ kind: 'info', message: 'Generating AI execution plan from confirmed requirements...' });
    try {
      const res = await api.generatePlan(id);
      await loadAll();
      setExecFeedback({
        kind: 'success',
        message: `Execution plan created (${res.milestones.length} milestones, ${res.tasks.length} weighted tasks).`,
      });
    } catch (err) {
      setExecFeedback({
        kind: 'error',
        message: err instanceof Error ? err.message : 'Could not generate execution plan.',
      });
    } finally {
      setBusyAction(null);
    }
  };

  const handleAddTask = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!id || !newTaskTitle.trim()) return;
    setBusyAction('add-task');
    setExecFeedback(null);
    try {
      await api.createTask(id, {
        title: newTaskTitle.trim(),
        description: newTaskDesc.trim(),
        milestone_id: newTaskMs || null,
        status: 'not_started',
        priority: 'medium',
        customer_visible: true,
      });
      setNewTaskTitle('');
      setNewTaskDesc('');
      await loadAll();
      setExecFeedback({ kind: 'success', message: 'Task added to project execution plan.' });
    } catch (err) {
      setExecFeedback({ kind: 'error', message: err instanceof Error ? err.message : 'Could not add task.' });
    } finally {
      setBusyAction(null);
    }
  };

  const handleTaskUpdate = async (task: TaskItem, newStatus: TaskItem['status'], includeNote = false) => {
    const note = includeNote ? (taskNotes[task.id] || '').trim() : '';
    setBusyAction(`task:${task.id}`);
    setExecFeedback(null);
    try {
      const res = await api.updateTask(task.id, {
        status: newStatus,
        ...(note ? { progress_note: note } : {}),
      });
      if (note) {
        setTaskNotes((prev) => ({ ...prev, [task.id]: '' }));
      }
      await loadAll();
      setExecFeedback({
        kind: 'success',
        message: `Updated "${task.title}" → ${newStatus.replace('_', ' ')} (Execution progress: ${res.progress.execution_progress_pct}%).`,
      });
    } catch (err) {
      setExecFeedback({
        kind: 'error',
        message: err instanceof Error ? err.message : 'Could not update task progress.',
      });
    } finally {
      setBusyAction(null);
    }
  };

  const handleDeleteTask = async (taskId: string) => {
    setBusyAction(`del-task:${taskId}`);
    setExecFeedback(null);
    try {
      await api.deleteTask(taskId);
      await loadAll();
      setExecFeedback({ kind: 'success', message: 'Task removed.' });
    } catch (err) {
      setExecFeedback({ kind: 'error', message: err instanceof Error ? err.message : 'Could not delete task.' });
    } finally {
      setBusyAction(null);
    }
  };

  const handleMilestoneStatus = async (m: MilestoneItem, newStatus: MilestoneItem['status']) => {
    setBusyAction(`ms:${m.id}`);
    setExecFeedback(null);
    try {
      await api.updateMilestone(m.id, { status: newStatus });
      await loadAll();
      setExecFeedback({ kind: 'success', message: `Milestone "${m.title}" marked ${newStatus.replace('_', ' ')}.` });
    } catch (err) {
      setExecFeedback({ kind: 'error', message: err instanceof Error ? err.message : 'Could not update milestone status.' });
    } finally {
      setBusyAction(null);
    }
  };

  const handleCreateInvite = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!id) return;
    setBusyAction('create-invite');
    setCollabFeedback(null);
    try {
      const inv = await api.createInvitation(id, {
        recipient_email: inviteEmail || undefined,
        recipient_name: inviteName || undefined,
        passcode: invitePasscode.trim() || undefined,
      });
      const currentOrigin = typeof window !== 'undefined' ? window.location.origin.replace(/\/+$/, '') : '';
      let resolvedUrl = inv.token && currentOrigin ? `${currentOrigin}/invite/${inv.token}` : inv.invite_url || '';
      if (
        resolvedUrl &&
        currentOrigin &&
        !/^https?:\/\/(localhost|127\.0\.0\.1)(:\d+)?$/i.test(currentOrigin) &&
        /^https?:\/\/(localhost|127\.0\.0\.1)(:\d+)?\//i.test(resolvedUrl)
      ) {
        resolvedUrl = resolvedUrl.replace(/^https?:\/\/(localhost|127\.0\.0\.1)(:\d+)?/i, currentOrigin);
      }
      setLatestInviteUrl(resolvedUrl);
      setInvitePasscode('');
      // Immediately reflect the new active invitation (including Revoke button) before async reload completes
      setInvitations((prev) => [
        {
          id: inv.id,
          recipient_email: inv.recipient_email ?? inviteEmail ?? null,
          recipient_name: inv.recipient_name ?? inviteName ?? null,
          passcode_protected: inv.passcode_protected,
          status: inv.status || 'active',
          expires_at: inv.expires_at,
          created_at: inv.created_at || new Date().toISOString(),
        } as InvitationItem,
        ...prev.filter((x) => x.id !== inv.id),
      ]);
      await loadAll();
      setCollabFeedback({ kind: 'success', message: 'One-time customer invitation link created.' });
    } catch (err) {
      setCollabFeedback({ kind: 'error', message: err instanceof Error ? err.message : 'Failed to create invitation.' });
    } finally {
      setBusyAction(null);
    }
  };

  const handleRevokeInvite = async (invId: string) => {
    setBusyAction(`revoke:${invId}`);
    setCollabFeedback(null);
    try {
      await api.revokeInvitation(invId);
      await loadAll();
      setCollabFeedback({ kind: 'success', message: 'Invitation link revoked.' });
    } catch (err) {
      setCollabFeedback({ kind: 'error', message: err instanceof Error ? err.message : 'Could not revoke invitation.' });
    } finally {
      setBusyAction(null);
    }
  };

  const handlePostComment = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!id || !commentText.trim()) return;
    setBusyAction('post-comment');
    setCollabFeedback(null);
    try {
      await api.createComment(id, {
        content: commentText.trim(),
        comment_type: commentType,
        visibility: commentType === 'private_note' ? 'freelancer_only' : 'shared',
      });
      setCommentText('');
      await loadAll();
      setCollabFeedback({
        kind: 'success',
        message: commentType === 'private_note' ? 'Private freelancer-only note saved.' : 'Shared comment posted.',
      });
    } catch (err) {
      setCollabFeedback({ kind: 'error', message: err instanceof Error ? err.message : 'Could not post comment.' });
    } finally {
      setBusyAction(null);
    }
  };

  const handleReviewChange = async (changeId: string, decision: 'accepted' | 'rejected' | 'clarification_requested') => {
    setBusyAction(`change:${changeId}`);
    setCollabFeedback(null);
    try {
      await api.reviewChange(changeId, {
        decision,
        reviewer_note: `Reviewed as ${decision.replace('_', ' ')}`,
        create_revised_brief: decision === 'accepted',
      });
      await loadAll();
      setCollabFeedback({ kind: 'success', message: `Change request marked ${decision.replace('_', ' ')}.` });
    } catch (err) {
      setCollabFeedback({ kind: 'error', message: err instanceof Error ? err.message : 'Could not review change request.' });
    } finally {
      setBusyAction(null);
    }
  };

  const handleAskAssistant = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!id || !assistantQ.trim()) return;
    setBusyAction('assistant');
    setCollabFeedback(null);
    try {
      const resp = await api.askAssistant(id, assistantQ.trim());
      setAssistantHistory((prev) => [...prev, { q: assistantQ.trim(), a: resp.answer, sources: resp.sources }]);
      setAssistantQ('');
    } catch (err) {
      setCollabFeedback({ kind: 'error', message: err instanceof Error ? err.message : 'BriefAI could not answer right now.' });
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
          Loading project workspace...
        </div>
      </div>
    );
  }

  if (!detail) {
    return (
      <div className="min-h-screen bg-[#F8F7F2] flex flex-col">
        <Navbar />
        <div className="flex-1 max-w-2xl mx-auto px-4 py-16 text-center space-y-4">
          <AlertTriangle className="w-10 h-10 text-[#DC2626] mx-auto" />
          <h1 className="text-xl font-bold text-[#171717]">Unable to load project</h1>
          <p className="text-sm text-[#646464]">{loadError || 'Project not found or access denied.'}</p>
          <div className="flex items-center justify-center gap-3">
            <button
              type="button"
              onClick={() => void loadAll()}
              className="px-5 py-2.5 rounded-full bg-[#171717] text-white text-xs font-bold cursor-pointer"
            >
              Retry
            </button>
            <Link to="/dashboard" className="px-5 py-2.5 rounded-full border border-[#171717] text-[#171717] text-xs font-bold">
              Back to Dashboard
            </Link>
          </div>
        </div>
      </div>
    );
  }

  const primarySource = detail.sources[0];
  const latestBrief = detail.briefs[0];
  const latestBriefStage = latestBrief ? deriveBriefApprovalStage(latestBrief) : 'draft';
  const latestStageBadge = formatBriefStageBadge(latestBriefStage);
  const freelancerApprovedLatest = Boolean(
    latestBrief?.approvals.some((a) => a.user_role === 'freelancer' || a.user_id === user?.id)
  );
  const customerApprovedLatest = Boolean(latestBrief?.approvals.some((a) => a.user_role === 'customer'));

  const openOrPendingQuestions = detail.questions.filter((q) => q.status === 'open' || q.status === 'pending');
  const unansweredQuestions = detail.questions.filter((q) => q.status === 'open');
  const deferredQuestions = detail.questions.filter((q) => q.status === 'pending');
  const answeredQuestions = detail.questions.filter((q) => q.status === 'answered');
  const criticalPriorityQuestions = detail.questions.filter((q) => String(q.priority).toLowerCase() === 'critical');
  const highPriorityQuestions = detail.questions.filter((q) => String(q.priority).toLowerCase() === 'high');
  const mediumPriorityQuestions = detail.questions.filter((q) => String(q.priority).toLowerCase() === 'medium');
  const lowPriorityQuestions = detail.questions.filter((q) => String(q.priority).toLowerCase() === 'low');
  const filteredQuestions = detail.questions.filter((q) => {
    if (questionFilter === 'open') return q.status === 'open';
    if (questionFilter === 'pending') return q.status === 'pending';
    if (questionFilter === 'answered') return q.status === 'answered';
    if (questionFilter === 'high') return ['critical', 'high'].includes(String(q.priority).toLowerCase());
    if (questionFilter === 'medium') return String(q.priority).toLowerCase() === 'medium';
    if (questionFilter === 'low') return String(q.priority).toLowerCase() === 'low';
    return true;
  });

  const confirmedReqs = detail.requirements.filter((r) => r.status === 'confirmed' && r.requirement_type !== 'negative_constraint');
  const exclusionReqs = detail.requirements.filter((r) => r.requirement_type === 'negative_constraint');
  const unclearReqs = detail.requirements.filter((r) => r.status === 'unclear');
  const tentativeDeliverables = detail.requirements.filter(
    (r) =>
      r.status === 'unclear' &&
      (r.requirement_type === 'deliverable' || r.requirement_type === 'functional' || r.requires_human_review)
  );
  const missingDecisionList =
    latestBrief?.content_json?.open_decisions && latestBrief.content_json.open_decisions.length > 0
      ? latestBrief.content_json.open_decisions
      : detail.readiness?.critical_unresolved || [];
  const criticalUnresolvedList = detail.readiness?.critical_unresolved || [];
  const detectedConflicts = detail.latest_analysis_run?.conflicts || [];
  const pendingChangesCount = changes.filter((c) => c.status === 'pending_review').length;
  const pendingApprovalsCount = latestBrief && latestBriefStage !== 'mutually_approved' ? 1 : 0;
  const alignmentScore = detail.journey?.alignment_score ?? null;
  const unresolvedAlignCount = detail.journey?.unresolved_alignment_findings ?? detail.journey?.unresolved_conflicts_count ?? 0;
  const sharedProgressUpdates = comments.filter((c) => c.visibility === 'shared').slice(-4).reverse();
  const upcomingMilestones = milestones.filter((m) => m.status !== 'completed');

  const mainNav: Array<{ id: MainSection; label: string; icon: React.ReactNode; badge?: number }> = [
    { id: 'overview', label: 'Overview', icon: <LayoutDashboard className="w-4 h-4" /> },
    { id: 'requirements', label: 'Requirements', icon: <FileSearch className="w-4 h-4" />, badge: openOrPendingQuestions.length || undefined },
    { id: 'alignment', label: 'Alignment', icon: <Scale className="w-4 h-4" />, badge: pendingApprovalsCount || undefined },
    { id: 'execution', label: 'Execution', icon: <ListChecks className="w-4 h-4" />, badge: detail.progress.blocked_tasks || undefined },
    { id: 'collaboration', label: 'Collaboration', icon: <Users className="w-4 h-4" />, badge: pendingChangesCount || undefined },
  ];

  const handleJourneyNavigate = (target: string) => {
    const valid: MainSection[] = ['overview', 'requirements', 'alignment', 'execution', 'collaboration'];
    if (valid.includes(target as MainSection)) {
      setSection(target as MainSection);
    }
  };

  return (
    <div className="min-h-screen bg-[#F8F7F2] flex flex-col">
      <Navbar />

      <main className="flex-1 max-w-7xl w-full mx-auto px-4 sm:px-6 lg:px-8 py-6 space-y-6">
        {/* Top Project Header */}
        <div className="editorial-card p-6 flex flex-wrap items-start justify-between gap-4">
          <div className="space-y-1.5">
            <Link
              to="/dashboard"
              className="inline-flex items-center gap-1.5 text-xs font-bold text-[#646464] hover:text-[#171717]"
            >
              <ArrowLeft className="w-3.5 h-3.5" /> Back to Dashboard
            </Link>
            <div className="flex flex-wrap items-center gap-2.5">
              <h1 className="text-2xl sm:text-3xl font-extrabold text-[#171717]">{detail.project.title}</h1>
              <StatusBadge status={detail.project.status} />
            </div>
            <p className="text-xs text-[#646464]">
              Customer: <strong className="text-[#171717]">{detail.project.customer_name || 'Not assigned yet'}</strong> ·
              Category: <span className="capitalize font-semibold">{detail.project.category.replace(/_/g, ' ')}</span> ·
              Readiness: <strong className="text-[#4565EF]">{Math.round(detail.project.readiness_score)}%</strong> ·
              Alignment: <strong className="text-[#7C3AED]">{alignmentScore !== null ? `${Math.round(alignmentScore)}%` : 'Pending'}</strong> ·
              Execution: <strong className="text-[#15803D]">{Math.round(detail.progress.execution_progress_pct)}%</strong>
              {lastSyncedAt && (
                <span className="ml-2 text-[11px] text-[#646464]">· Auto-synced {lastSyncedAt.toLocaleTimeString()}</span>
              )}
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={() => {
                setSection('alignment');
                setAlignSubTab('brief');
              }}
              className="inline-flex items-center gap-1.5 px-4 py-2.5 rounded-full border border-[#171717] bg-white hover:bg-[#171717] hover:text-white text-[#171717] text-xs font-bold transition-colors cursor-pointer"
            >
              <ShieldCheck className="w-3.5 h-3.5 text-[#4565EF]" />
              View Project Brief
            </button>
            <button
              type="button"
              onClick={() => setSection('execution')}
              className="inline-flex items-center gap-1.5 px-4 py-2.5 rounded-full bg-[#171717] hover:bg-[#4565EF] text-white text-xs font-bold transition-colors cursor-pointer"
            >
              <TrendingUp className="w-3.5 h-3.5 text-[#FFC83D]" />
              Update Progress
            </button>
            <button
              type="button"
              disabled={busyAction === 'analyse'}
              onClick={handleRerunAnalysis}
              className="inline-flex items-center gap-1.5 px-4 py-2.5 rounded-full border border-[#E3E1DC] bg-[#F8F7F2] hover:border-[#171717] text-[#171717] text-xs font-bold disabled:opacity-50 cursor-pointer"
            >
              <RefreshCw className={`w-3.5 h-3.5 ${busyAction === 'analyse' ? 'animate-spin' : ''}`} />
              {busyAction === 'analyse' ? 'Updating...' : 'Re-run AI Analysis'}
            </button>
          </div>
        </div>

        {/* Guided 7-Stage Project Journey Bar */}
        <ProjectJourneyBar
          journey={detail.journey}
          role="freelancer"
          onNavigateSection={handleJourneyNavigate}
        />

        {/* Simplified 5-Section Main Navigation */}
        <nav aria-label="Workspace sections" className="flex flex-wrap items-center gap-2 bg-white p-2 rounded-3xl border-2 border-[#171717]">
          {mainNav.map((item) => {
            const active = section === item.id;
            return (
              <button
                key={item.id}
                type="button"
                onClick={() => setSection(item.id)}
                className={`inline-flex items-center gap-2 px-4 py-2.5 rounded-2xl text-xs font-bold transition-all cursor-pointer ${
                  active
                    ? 'bg-[#171717] text-white shadow-sm'
                    : 'text-[#404040] hover:bg-[#F8F7F2]'
                }`}
              >
                {item.icon}
                <span>{item.label}</span>
                {item.badge !== undefined && item.badge > 0 && (
                  <span
                    className={`px-2 py-0.5 rounded-full text-[10px] font-extrabold ${
                      active ? 'bg-[#FFC83D] text-[#171717]' : 'bg-[#EEF2FF] text-[#4565EF]'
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
        {/* SECTION 1: OVERVIEW                                                   */}
        {/* ===================================================================== */}
        {section === 'overview' && (
          <div className="space-y-6">
            {/* Three Distinct Metrics + Brief Approval */}
            <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
              <div className="editorial-card p-5">
                <div className="text-xs font-bold uppercase tracking-wider text-[#646464]">Requirement Readiness</div>
                <div className="text-3xl font-extrabold text-[#4565EF] mt-2" style={{ fontFamily: 'var(--font-display)' }}>
                  {Math.round(detail.project.readiness_score)}%
                </div>
                <div className="text-xs text-[#646464] mt-1">
                  {confirmedReqs.length} confirmed · {unclearReqs.length} unclear · {openOrPendingQuestions.length} open Qs
                </div>
              </div>

              <div className="editorial-card p-5">
                <div className="text-xs font-bold uppercase tracking-wider text-[#646464]">Expectation Alignment (AlignAI)</div>
                <div className="text-3xl font-extrabold text-[#7C3AED] mt-2" style={{ fontFamily: 'var(--font-display)' }}>
                  {alignmentScore !== null ? `${Math.round(alignmentScore)}%` : 'Pending'}
                </div>
                <div className="text-xs text-[#646464] mt-1">
                  {alignmentScore !== null
                    ? unresolvedAlignCount > 0
                      ? `${unresolvedAlignCount} unresolved finding(s)`
                      : 'Expectations aligned'
                    : 'Expectation Twin awaiting both perspectives'}
                </div>
              </div>

              <div className="editorial-card p-5">
                <div className="text-xs font-bold uppercase tracking-wider text-[#646464]">Execution Progress (BriefSync)</div>
                <div className="text-3xl font-extrabold text-[#15803D] mt-2" style={{ fontFamily: 'var(--font-display)' }}>
                  {Math.round(detail.progress.execution_progress_pct)}%
                </div>
                <div className="text-xs text-[#646464] mt-1">
                  {detail.progress.completed_tasks}/{detail.progress.total_tasks} tasks completed
                </div>
              </div>

              <div className="editorial-card p-5">
                <div className="text-xs font-bold uppercase tracking-wider text-[#646464]">Project Brief Status</div>
                <div className="mt-2">
                  <span className={`inline-flex px-3 py-1 rounded-full border text-xs font-bold ${latestStageBadge.classes}`}>
                    {latestStageBadge.label}
                  </span>
                </div>
                <div className="text-xs text-[#646464] mt-2">
                  {latestBrief ? `${latestBrief.label} (${latestBrief.approvals.length}/2 approvals)` : 'No brief yet'}
                </div>
              </div>
            </div>

            {/* Prominent USP Shortcuts Banner when AlignAI findings need resolution */}
            {unresolvedAlignCount > 0 && (
              <div className="rounded-3xl bg-[#F7EFFB] border-2 border-[#7C3AED] p-5 flex flex-wrap items-center justify-between gap-4">
                <div className="space-y-0.5">
                  <div className="text-xs font-bold uppercase tracking-wider text-[#581C87] flex items-center gap-1.5">
                    <Scale className="w-4 h-4" /> AlignAI · Expectation Twin &amp; AI Scope Mediator
                  </div>
                  <div className="text-sm font-bold text-[#171717]">
                    {unresolvedAlignCount} unresolved expectation difference{unresolvedAlignCount === 1 ? '' : 's'} detected between Customer and Freelancer.
                  </div>
                </div>
                <button
                  type="button"
                  onClick={() => {
                    setSection('alignment');
                    setAlignSubTab('alignai');
                  }}
                  className="inline-flex items-center gap-1.5 px-5 py-2.5 rounded-full bg-[#581C87] hover:bg-[#171717] text-white text-xs font-bold cursor-pointer transition-colors"
                >
                  <Scale className="w-3.5 h-3.5" />
                  Resolve Expectations
                </button>
              </div>
            )}

            {/* BriefSync — Project Tracking + Recent Project Activity */}
            <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
              <section aria-label="BriefSync Project Tracking" className="lg:col-span-7 editorial-card p-6 space-y-4">
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <div>
                    <span className="text-[11px] font-bold uppercase tracking-wider text-[#4565EF]">
                      BriefSync — Project Tracking
                    </span>
                    <h2 className="text-lg font-bold text-[#171717] mt-0.5">
                      Actual Execution Progress ({detail.progress.execution_progress_pct}%)
                    </h2>
                    <p className="text-xs text-[#646464] mt-0.5">{detail.progress.progress_summary}</p>
                  </div>
                  <button
                    type="button"
                    onClick={() => setSection('execution')}
                    className="inline-flex items-center gap-1.5 px-4 py-2 rounded-full bg-[#4565EF] hover:bg-[#3251DB] text-white text-xs font-bold cursor-pointer"
                  >
                    <TrendingUp className="w-3.5 h-3.5" />
                    Update Progress
                  </button>
                </div>

                <div className="w-full h-3.5 bg-[#F0EFEA] rounded-full overflow-hidden border border-[#E3E1DC]">
                  <div
                    className="h-full bg-[#5AC484] rounded-full transition-all"
                    style={{ width: `${detail.progress.execution_progress_pct}%` }}
                  />
                </div>

                <div className="grid grid-cols-2 sm:grid-cols-4 gap-2.5 text-xs">
                  <div className="p-3 rounded-xl bg-[#EBF9F0] border border-[#5AC484]/50">
                    <div className="font-bold text-[#14532D]">{detail.progress.completed_tasks}</div>
                    <div className="text-[#14532D]/80">Completed</div>
                  </div>
                  <div className="p-3 rounded-xl bg-[#EEF2FF] border border-[#4565EF]/40">
                    <div className="font-bold text-[#1E3A8A]">{detail.progress.in_progress_tasks}</div>
                    <div className="text-[#1E3A8A]/80">In Progress</div>
                  </div>
                  <div className="p-3 rounded-xl bg-[#FEF2F2] border border-[#FCA5A5]">
                    <div className="font-bold text-[#991B1B]">{detail.progress.blocked_tasks}</div>
                    <div className="text-[#991B1B]/80">Blocked</div>
                  </div>
                  <div className="p-3 rounded-xl bg-[#F8F7F2] border border-[#E3E1DC]">
                    <div className="font-bold text-[#171717]">{detail.progress.pending_tasks}</div>
                    <div className="text-[#646464]">Pending</div>
                  </div>
                </div>

                {/* Upcoming Milestones */}
                {upcomingMilestones.length > 0 && (
                  <div className="space-y-1.5 pt-1">
                    <div className="text-[11px] font-bold uppercase tracking-wider text-[#646464]">
                      Upcoming Milestones ({detail.progress.completed_milestones}/{detail.progress.total_milestones} done)
                    </div>
                    <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                      {upcomingMilestones.slice(0, 2).map((m) => (
                        <div key={m.id} className="p-2.5 rounded-xl bg-[#F8F7F2] border border-[#E3E1DC] flex items-center justify-between gap-2 text-xs">
                          <span className="font-semibold text-[#171717] truncate">
                            M{m.sequence_order}: {m.title}
                          </span>
                          <StatusBadge status={m.status} />
                        </div>
                      ))}
                    </div>
                  </div>
                )}

                {/* Latest Shared Progress Updates */}
                {sharedProgressUpdates.length > 0 && (
                  <div className="space-y-1.5 pt-1">
                    <div className="text-[11px] font-bold uppercase tracking-wider text-[#646464]">
                      Latest Shared Progress Updates
                    </div>
                    <div className="space-y-1.5">
                      {sharedProgressUpdates.slice(0, 2).map((u) => (
                        <div key={u.id} className="p-2.5 rounded-xl bg-[#EEF2FF]/60 border border-[#4565EF]/25 text-xs text-[#171717]">
                          <span className="font-bold">{u.author_name}:</span> {u.content}
                        </div>
                      ))}
                    </div>
                  </div>
                )}

                <div className="flex flex-wrap gap-2 pt-2 border-t border-[#E3E1DC]">
                  <button
                    type="button"
                    onClick={() => {
                      setSection('alignment');
                      setAlignSubTab('brief');
                    }}
                    className="px-3.5 py-2 rounded-full border border-[#171717] bg-white hover:bg-[#171717] hover:text-white text-xs font-bold transition-colors cursor-pointer"
                  >
                    View Project Brief
                  </button>
                  <button
                    type="button"
                    onClick={() => {
                      setSection('alignment');
                      setAlignSubTab('alignai');
                    }}
                    className="px-3.5 py-2 rounded-full border border-[#7C3AED] bg-[#F7EFFB] hover:bg-[#7C3AED] hover:text-white text-[#581C87] text-xs font-bold transition-colors cursor-pointer"
                  >
                    {unresolvedAlignCount > 0 ? `Resolve Expectations (${unresolvedAlignCount})` : 'Open AlignAI'}
                  </button>
                  <button
                    type="button"
                    onClick={() => {
                      setSection('requirements');
                      setReqSubTab('questions');
                    }}
                    className="px-3.5 py-2 rounded-full border border-[#E3E1DC] bg-[#F8F7F2] hover:border-[#171717] text-xs font-bold text-[#171717] cursor-pointer"
                  >
                    ClarityEngine ({openOrPendingQuestions.length})
                  </button>
                  <button
                    type="button"
                    onClick={() => {
                      setSection('collaboration');
                      setCollabSubTab('invite');
                    }}
                    className="px-3.5 py-2 rounded-full border border-[#E3E1DC] bg-[#F8F7F2] hover:border-[#171717] text-xs font-bold text-[#171717] cursor-pointer"
                  >
                    {detail.project.customer_joined ? 'Customer Joined ✓' : 'Invite Customer'}
                  </button>
                  <button
                    type="button"
                    onClick={() => {
                      setSection('requirements');
                      setReqSubTab('briefdna');
                    }}
                    className="px-3.5 py-2 rounded-full border border-[#2F5D50] bg-emerald-50 hover:bg-[#2F5D50] hover:text-white text-[#2F5D50] text-xs font-bold transition-colors cursor-pointer"
                  >
                    BriefDNA Graph
                  </button>
                  <button
                    type="button"
                    onClick={() => {
                      setSection('alignment');
                      setAlignSubTab('simulator');
                    }}
                    className="px-3.5 py-2 rounded-full border border-[#2F5D50] bg-emerald-50 hover:bg-[#2F5D50] hover:text-white text-[#2F5D50] text-xs font-bold transition-colors cursor-pointer"
                  >
                    Scope Simulator
                  </button>
                  <button
                    type="button"
                    onClick={() => {
                      setSection('execution');
                      setExecSubTab('doneproof');
                    }}
                    className="px-3.5 py-2 rounded-full border border-[#2F5D50] bg-emerald-50 hover:bg-[#2F5D50] hover:text-white text-[#2F5D50] text-xs font-bold transition-colors cursor-pointer"
                  >
                    DoneProof Verification
                  </button>
                </div>
              </section>

              {/* Recent Project Activity */}
              <div className="lg:col-span-5 editorial-card p-6 space-y-3">
                <h2 className="text-base font-bold text-[#171717] flex items-center gap-2">
                  <Activity className="w-4 h-4 text-[#4565EF]" />
                  Recent Project Activity
                </h2>
                {!detail.recent_activity || detail.recent_activity.length === 0 ? (
                  <p className="text-xs text-[#646464]">Activity events will appear as decisions and updates occur.</p>
                ) : (
                  <ul className="space-y-2.5 max-h-64 overflow-y-auto">
                    {detail.recent_activity.map((act) => (
                      <li key={act.id} className="p-3 rounded-xl bg-[#F8F7F2] border border-[#E3E1DC] text-xs">
                        <div className="font-semibold text-[#171717]">{formatActivityLabel(act.action, act.details)}</div>
                        {act.created_at && (
                          <div className="text-[11px] text-[#646464] mt-0.5 flex items-center gap-1">
                            <Clock className="w-3 h-3" />
                            {new Date(act.created_at).toLocaleString()}
                          </div>
                        )}
                      </li>
                    ))}
                  </ul>
                )}
              </div>
            </div>
          </div>
        )}

        {/* ===================================================================== */}
        {/* SECTION 2: REQUIREMENTS (EvidenceTrace, Sources, ClarityEngine)       */}
        {/* ===================================================================== */}
        {section === 'requirements' && (
          <div className="space-y-5">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div className="inline-flex flex-wrap gap-1.5 bg-white p-1.5 rounded-full border border-[#E3E1DC]">
                {[
                  { id: 'evidencetrace', label: `EvidenceTrace & Scope (${detail.requirements.length})` },
                  { id: 'questions', label: `ClarityEngine Questions (${openOrPendingQuestions.length} open)` },
                  { id: 'sources', label: `Supporting Documents (${detail.sources.length})` },
                  { id: 'briefdna', label: 'BriefDNA · Knowledge Graph' },
                ].map((sub) => (
                  <button
                    key={sub.id}
                    type="button"
                    onClick={() => setReqSubTab(sub.id as ReqSubTab)}
                    className={`px-4 py-1.5 rounded-full text-xs font-bold cursor-pointer transition-colors ${
                      reqSubTab === sub.id ? 'bg-[#4565EF] text-white' : 'text-[#404040] hover:bg-[#F8F7F2]'
                    }`}
                  >
                    {sub.label}
                  </button>
                ))}
              </div>
            </div>

            {reqFeedback && (
              <div
                role={reqFeedback.kind === 'error' ? 'alert' : 'status'}
                className={`p-3.5 rounded-2xl border text-xs font-semibold flex items-center justify-between gap-2 ${
                  reqFeedback.kind === 'error'
                    ? 'bg-[#FEF2F2] border-[#FCA5A5] text-[#991B1B]'
                    : reqFeedback.kind === 'success'
                    ? 'bg-[#EBF9F0] border-[#5AC484] text-[#14532D]'
                    : 'bg-[#EEF2FF] border-[#4565EF]/40 text-[#1E3A8A]'
                }`}
              >
                <span>{reqFeedback.message}</span>
                {reqFeedback.kind === 'error' && (
                  <button
                    type="button"
                    onClick={handleRerunAnalysis}
                    className="px-3 py-1 rounded-full bg-[#171717] text-white text-[11px] font-bold cursor-pointer"
                  >
                    Retry
                  </button>
                )}
              </div>
            )}

            {reqSubTab === 'evidencetrace' && (
              <div className="space-y-6">
                {/* Complete Requirement Intelligence Summary (Dynamic Persisted Counts) */}
                <div className="grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-8 gap-2.5 text-xs">
                  {[
                    { label: 'Confirmed', count: confirmedReqs.length, cls: 'bg-[#EBF9F0] border-[#5AC484] text-[#14532D]' },
                    { label: 'Unclear', count: unclearReqs.length, cls: 'bg-[#FEF9E7] border-[#FFC83D] text-[#78350F]' },
                    { label: 'Missing Decisions', count: missingDecisionList.length, cls: 'bg-[#FFF0E8] border-[#FF793E] text-[#9A3412]' },
                    { label: 'Tentative Items', count: tentativeDeliverables.length, cls: 'bg-[#FEF9E7] border-[#F59E0B] text-[#78350F]' },
                    { label: 'Exclusions', count: exclusionReqs.length, cls: 'bg-[#F7EFFB] border-[#C287D8] text-[#581C87]' },
                    { label: 'Contradictions', count: detectedConflicts.length, cls: 'bg-[#FEF2F2] border-[#FCA5A5] text-[#991B1B]' },
                    { label: 'Critical Open', count: criticalUnresolvedList.length, cls: 'bg-[#FEF2F2] border-[#DC2626] text-[#991B1B]' },
                    { label: 'Sources', count: detail.sources.length, cls: 'bg-[#EEF2FF] border-[#4565EF]/40 text-[#1E3A8A]' },
                  ].map((m) => (
                    <div key={m.label} className={`p-3 rounded-2xl border ${m.cls}`}>
                      <div className="text-lg font-extrabold leading-tight">{m.count}</div>
                      <div className="text-[10px] font-bold uppercase tracking-wide mt-0.5">{m.label}</div>
                    </div>
                  ))}
                </div>

                {/* Missing Decisions, Critical Unresolved & Tentative Deliverables Strip */}
                {(missingDecisionList.length > 0 || tentativeDeliverables.length > 0) && (
                  <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
                    <div className="editorial-card p-5 space-y-2.5">
                      <div className="flex items-center justify-between gap-2">
                        <h3 className="text-xs font-bold uppercase tracking-wider text-[#9A3412]">
                          Missing &amp; Critical Unresolved Decisions ({missingDecisionList.length})
                        </h3>
                        <span className="text-[11px] font-semibold text-[#646464]">No fabricated quotes — To be confirmed</span>
                      </div>
                      {missingDecisionList.length === 0 ? (
                        <p className="text-xs text-[#646464]">No missing decisions currently flagged.</p>
                      ) : (
                        <ul className="space-y-1.5 text-xs">
                          {missingDecisionList.slice(0, 8).map((item, idx) => (
                            <li key={`${item}-${idx}`} className="p-2.5 rounded-xl bg-[#FFF7ED] border border-[#FDBA74] text-[#7C2D12] flex items-center justify-between gap-2">
                              <span className="font-semibold">{item}</span>
                              {criticalUnresolvedList.some((c) => item.toLowerCase().includes(c.toLowerCase()) || c.toLowerCase().includes(item.toLowerCase())) && (
                                <span className="px-2 py-0.5 rounded-full bg-[#DC2626] text-white text-[10px] font-bold shrink-0">Critical</span>
                              )}
                            </li>
                          ))}
                        </ul>
                      )}
                    </div>

                    <div className="editorial-card p-5 space-y-2.5">
                      <div className="flex items-center justify-between gap-2">
                        <h3 className="text-xs font-bold uppercase tracking-wider text-[#78350F]">
                          Unconfirmed / Tentative Deliverables ({tentativeDeliverables.length})
                        </h3>
                        <span className="text-[11px] font-semibold text-[#646464]">Excluded from confirmed checklist until verified</span>
                      </div>
                      {tentativeDeliverables.length === 0 ? (
                        <p className="text-xs text-[#646464]">No tentative or unconfirmed deliverables pending review.</p>
                      ) : (
                        <ul className="space-y-1.5 text-xs">
                          {tentativeDeliverables.slice(0, 8).map((t) => (
                            <li key={t.id} className="p-2.5 rounded-xl bg-[#FEF9E7] border border-[#FFC83D] text-[#78350F] space-y-0.5">
                              <div className="font-bold text-[#171717]">
                                <span className="font-mono text-[#646464] mr-1.5">{t.req_code}</span>
                                {t.title}
                              </div>
                              <div className="text-[11px]">{t.uncertainty_reason || t.description}</div>
                            </li>
                          ))}
                        </ul>
                      )}
                    </div>
                  </div>
                )}

                {/* Detected Contradictions & AI Engine Transparency */}
                {detail.latest_analysis_run && (
                  <div className="flex flex-wrap items-center justify-between gap-2 px-4 py-2.5 rounded-2xl bg-white border border-[#E3E1DC] text-xs text-[#646464]">
                    <span>
                      <strong>AI Analysis Provenance:</strong> {detail.latest_analysis_run.provider_used} ({detail.latest_analysis_run.model_used})
                      {detail.latest_analysis_run.used_fallback ? ' · Deterministic + ONNX Neural Fallback active' : ' · Live LLM + ONNX Neural Verification'}
                    </span>
                    <span className="font-mono text-[11px]">
                      Latency: {detail.latest_analysis_run.latency_ms} ms
                    </span>
                  </div>
                )}

                {detail.latest_analysis_run?.conflicts && detail.latest_analysis_run.conflicts.length > 0 && (
                  <div className="rounded-2xl bg-[#FEF2F2] border-2 border-[#DC2626] p-4 space-y-2">
                    <div className="text-xs font-bold uppercase tracking-wider text-[#991B1B] flex items-center gap-1.5">
                      <AlertTriangle className="w-4 h-4 text-[#DC2626]" />
                      Detected Scope Contradictions ({detail.latest_analysis_run.conflicts.length})
                    </div>
                    {detail.latest_analysis_run.conflicts.map((conf) => (
                      <div key={conf.id} className="text-xs text-[#7F1D1D] bg-white/80 p-3 rounded-xl border border-[#FCA5A5]">
                        <div className="font-bold">{conf.title}</div>
                        <p className="mt-0.5">{conf.description}</p>
                        {conf.quotes && conf.quotes.length > 0 && (
                          <p className="italic mt-1">Evidence: {conf.quotes.map((q) => `"${q}"`).join(' vs. ')}</p>
                        )}
                      </div>
                    ))}
                  </div>
                )}

                {primarySource && (
                  <EvidenceCanvas
                    originalRequest={primarySource.content_text}
                    requirements={detail.requirements}
                    selectedReqId={selectedReqId}
                    onSelectReq={setSelectedReqId}
                    onUpdateStatus={handleReqStatusUpdate}
                  />
                )}

                {/* Quick Status Breakdown + Exclusions + Freelancer Overrides */}
                <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
                  <div className="lg:col-span-7 editorial-card p-6 space-y-4">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <h2 className="text-base font-bold text-[#171717]">Requirement Verification Controls</h2>
                      <span className="text-xs text-[#646464]">
                        {confirmedReqs.length} confirmed · {unclearReqs.length} unclear · {exclusionReqs.length} explicit exclusions
                      </span>
                    </div>
                    <div className="space-y-2.5 max-h-[420px] overflow-y-auto pr-1">
                      {detail.requirements.map((r) => (
                        <div key={r.id} className="p-3.5 rounded-2xl border border-[#E3E1DC] bg-[#F8F7F2] flex flex-wrap items-center justify-between gap-3">
                          <div className="min-w-[200px] flex-1">
                            <div className="flex flex-wrap items-center gap-1.5">
                              <span className="text-[11px] font-mono text-[#646464]">{r.req_code}</span>
                              {r.source_id && (
                                <span className="px-2 py-0.5 rounded-full bg-[#EEF2FF] text-[#1E3A8A] text-[10px] font-mono font-bold">
                                  {r.source_id}
                                  {r.source_filename ? ` · ${r.source_filename}` : ''}
                                  {r.page_number && r.page_number > 1 ? ` · p.${r.page_number}` : ''}
                                </span>
                              )}
                              <span className="font-bold text-sm text-[#171717]">{r.title}</span>
                              {r.requirement_type === 'negative_constraint' && (
                                <span className="px-2 py-0.5 rounded-full bg-[#F7EFFB] border border-[#C287D8] text-[10px] font-bold text-[#581C87]">
                                  Explicit Exclusion
                                </span>
                              )}
                              <StatusBadge status={r.status} />
                            </div>
                            {r.source_quote && (
                              <p className="text-xs text-[#404040] italic mt-1">&ldquo;{r.source_quote}&rdquo;</p>
                            )}
                          </div>
                          <div className="flex items-center gap-1.5">
                            <button
                              type="button"
                              disabled={busyAction === `req:${r.id}` || r.status === 'confirmed'}
                              onClick={() => handleReqStatusUpdate(r, 'confirmed')}
                              className="px-2.5 py-1 rounded-full bg-[#EBF9F0] border border-[#5AC484] text-[#14532D] text-[11px] font-bold disabled:opacity-40 cursor-pointer"
                            >
                              Confirm
                            </button>
                            <button
                              type="button"
                              disabled={busyAction === `req:${r.id}` || r.status === 'unclear'}
                              onClick={() => handleReqStatusUpdate(r, 'unclear')}
                              className="px-2.5 py-1 rounded-full bg-[#FEF9E7] border border-[#FFC83D] text-[#78350F] text-[11px] font-bold disabled:opacity-40 cursor-pointer"
                            >
                              Unclear
                            </button>
                            <button
                              type="button"
                              disabled={busyAction === `req:${r.id}` || r.status === 'rejected'}
                              onClick={() => handleReqStatusUpdate(r, 'rejected')}
                              className="px-2.5 py-1 rounded-full bg-[#FEF2F2] border border-[#FCA5A5] text-[#991B1B] text-[11px] font-bold disabled:opacity-40 cursor-pointer"
                            >
                              Exclude
                            </button>
                          </div>
                        </div>
                      ))}
                    </div>
                  </div>

                  <div className="lg:col-span-5">
                    {detail.readiness && <ReadinessPanel readiness={detail.readiness} />}
                  </div>
                </div>
              </div>
            )}

            {reqSubTab === 'questions' && (
              <div className="space-y-4">
                {/* ClarityEngine Priority & Decision Status Intelligence Bar */}
                <div className="editorial-card p-4 space-y-3">
                  <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                    <span className="font-bold text-[#171717]">
                      ClarityEngine Question Intelligence ({detail.questions.length} total)
                    </span>
                    <div className="flex flex-wrap gap-2 text-[11px]">
                      <span className="px-2.5 py-0.5 rounded-full bg-[#FEF2F2] border border-[#FCA5A5] text-[#991B1B] font-bold">
                        Critical/High: {criticalPriorityQuestions.length + highPriorityQuestions.length}
                      </span>
                      <span className="px-2.5 py-0.5 rounded-full bg-[#FEF9E7] border border-[#FFC83D] text-[#78350F] font-bold">
                        Medium: {mediumPriorityQuestions.length}
                      </span>
                      <span className="px-2.5 py-0.5 rounded-full bg-[#F8F7F2] border border-[#E3E1DC] text-[#646464] font-bold">
                        Low: {lowPriorityQuestions.length}
                      </span>
                      <span className="px-2.5 py-0.5 rounded-full bg-[#FFF0E8] border border-[#FF793E] text-[#9A3412] font-bold">
                        Unanswered: {unansweredQuestions.length}
                      </span>
                      <span className="px-2.5 py-0.5 rounded-full bg-[#EEF2FF] border border-[#4565EF]/40 text-[#1E3A8A] font-bold">
                        Deferred: {deferredQuestions.length}
                      </span>
                      <span className="px-2.5 py-0.5 rounded-full bg-[#EBF9F0] border border-[#5AC484] text-[#14532D] font-bold">
                        Resolved/Answered: {answeredQuestions.length}
                      </span>
                    </div>
                  </div>
                  <div className="flex flex-wrap gap-1.5">
                    {[
                      { id: 'all', label: `All (${detail.questions.length})` },
                      { id: 'open', label: `Unanswered (${unansweredQuestions.length})` },
                      { id: 'pending', label: `Deferred (${deferredQuestions.length})` },
                      { id: 'answered', label: `Answered (${answeredQuestions.length})` },
                      { id: 'high', label: `Critical / High (${criticalPriorityQuestions.length + highPriorityQuestions.length})` },
                      { id: 'medium', label: `Medium (${mediumPriorityQuestions.length})` },
                      { id: 'low', label: `Low (${lowPriorityQuestions.length})` },
                    ].map((f) => (
                      <button
                        key={f.id}
                        type="button"
                        onClick={() => setQuestionFilter(f.id as typeof questionFilter)}
                        className={`px-3 py-1 rounded-full text-[11px] font-bold border cursor-pointer transition-colors ${
                          questionFilter === f.id
                            ? 'bg-[#171717] text-white border-[#171717]'
                            : 'bg-[#F8F7F2] text-[#404040] border-[#E3E1DC] hover:border-[#171717]'
                        }`}
                      >
                        {f.label}
                      </button>
                    ))}
                  </div>
                </div>

                {filteredQuestions.length === 0 ? (
                  <div className="editorial-card p-6 text-sm text-[#14532D] bg-[#EBF9F0] border-[#5AC484]">
                    {detail.questions.length === 0
                      ? 'No open clarification questions for this project.'
                      : 'No questions match the selected filter.'}
                  </div>
                ) : (
                  filteredQuestions.map((q) => {
                    const qState = questionStatusMap[q.id];
                    const isSaving = qState?.state === 'saving' || qState?.state === 'reanalysing';
                    return (
                      <div key={q.id} className="editorial-card p-5 space-y-3">
                        <div className="flex flex-wrap items-start justify-between gap-2">
                          <div className="flex flex-wrap items-center gap-2">
                            <span className="text-xs font-mono text-[#646464]">{q.question_code}</span>
                            <span
                              className={`px-2 py-0.5 rounded-full text-[10px] font-extrabold uppercase border ${
                                ['critical', 'high'].includes(String(q.priority).toLowerCase())
                                  ? 'bg-[#FEF2F2] border-[#FCA5A5] text-[#991B1B]'
                                  : String(q.priority).toLowerCase() === 'medium'
                                  ? 'bg-[#FEF9E7] border-[#FFC83D] text-[#78350F]'
                                  : 'bg-[#F8F7F2] border-[#E3E1DC] text-[#646464]'
                              }`}
                            >
                              {q.priority} priority
                            </span>
                            <span className="font-bold text-[#171717]">{q.question}</span>
                          </div>
                          <StatusBadge
                            status={
                              q.status === 'answered'
                                ? 'completed'
                                : q.status === 'pending'
                                ? 'under_review'
                                : 'awaiting_clarification'
                            }
                          />
                        </div>
                        <p className="text-xs text-[#404040]">
                          <strong>Customer-friendly wording:</strong> {q.simple_question}
                        </p>
                        <p className="text-xs text-[#646464]">
                          <strong>Why it matters:</strong> {q.reason}
                        </p>
                        {q.priority_justification && (
                          <p className="text-xs text-[#4565EF] font-medium">
                            <strong>Priority rationale ({q.priority}):</strong> {q.priority_justification}
                          </p>
                        )}
                        {q.affected_deliverables && q.affected_deliverables.length > 0 && (
                          <p className="text-[11px] text-[#646464]">
                            <strong>Affected deliverables:</strong> {q.affected_deliverables.join(', ')}
                          </p>
                        )}
                        {q.suggested_options && q.suggested_options.length > 0 && (
                          <div className="flex flex-wrap gap-1.5">
                            {q.suggested_options.map((opt) => {
                              const isNotSure = /^not sure/i.test(opt.trim());
                              const isDecideLater = /^decide later/i.test(opt.trim());
                              const aType: 'custom' | 'not_sure' | 'decide_later' = isNotSure
                                ? 'not_sure'
                                : isDecideLater
                                ? 'decide_later'
                                : 'custom';
                              const alreadyPicked = q.answers?.some((a) => a.answer_text === opt);
                              return (
                                <button
                                  key={opt}
                                  type="button"
                                  disabled={isSaving}
                                  aria-pressed={Boolean(alreadyPicked)}
                                  onClick={() => handleAnswerQuestion(q.id, opt, aType)}
                                  className={`px-3 py-1 rounded-full border text-[11px] font-semibold transition-colors cursor-pointer disabled:opacity-50 ${
                                    alreadyPicked
                                      ? 'bg-[#4565EF] border-[#4565EF] text-white'
                                      : 'bg-[#EEF2FF] hover:bg-[#4565EF] hover:text-white border-[#4565EF]/40 text-[#1E3A8A]'
                                  }`}
                                >
                                  {alreadyPicked ? '✓ ' : ''}
                                  {opt}
                                </button>
                              );
                            })}
                          </div>
                        )}

                        {q.answers && q.answers.length > 0 && (
                          <div className="space-y-1.5">
                            {q.answers.map((a) => (
                              <div
                                key={a.id}
                                className={`p-3 rounded-xl border text-xs ${
                                  a.answer_type === 'not_sure' || a.answer_type === 'decide_later'
                                    ? 'bg-[#FEF9E7] border-[#FFC83D] text-[#78350F]'
                                    : 'bg-[#EBF9F0] border-[#5AC484] text-[#14532D]'
                                }`}
                              >
                                <span className="font-bold uppercase mr-2">[{a.answered_by_role} · {a.answer_type.replace('_', ' ')}]</span>
                                {a.answer_text}
                              </div>
                            ))}
                          </div>
                        )}

                        {qState && (
                          <div
                            className={`p-2.5 rounded-xl text-xs font-semibold flex items-center justify-between gap-2 ${
                              qState.state === 'error'
                                ? 'bg-[#FEF2F2] text-[#991B1B] border border-[#FCA5A5]'
                                : qState.state === 'updated'
                                ? 'bg-[#EBF9F0] text-[#14532D] border border-[#5AC484]'
                                : 'bg-[#EEF2FF] text-[#1E3A8A] border border-[#4565EF]/40'
                            }`}
                          >
                            <span className="flex items-center gap-1.5">
                              {isSaving && <Loader2 className="w-3.5 h-3.5 animate-spin" />}
                              {qState.text}
                            </span>
                            {qState.retryable && (
                              <button
                                type="button"
                                onClick={handleRerunAnalysis}
                                className="px-3 py-1 rounded-full bg-[#171717] text-white text-[11px] font-bold cursor-pointer"
                              >
                                Retry Analysis
                              </button>
                            )}
                          </div>
                        )}

                        {(q.status === 'open' || q.status === 'pending') && (
                          <div className="flex gap-2 pt-1">
                            <input
                              type="text"
                              value={qAnswers[q.id] || ''}
                              onChange={(e) => setQAnswers((p) => ({ ...p, [q.id]: e.target.value }))}
                              placeholder="Record confirmed answer directly..."
                              className="flex-1 rounded-xl border border-[#E3E1DC] bg-[#F8F7F2] focus:bg-white px-3.5 py-2 text-sm"
                            />
                            <button
                              type="button"
                              disabled={isSaving || !qAnswers[q.id]?.trim()}
                              onClick={() => handleAnswerQuestion(q.id)}
                              className="px-4 py-2 rounded-full bg-[#171717] hover:bg-[#4565EF] disabled:opacity-50 text-white text-xs font-bold cursor-pointer"
                            >
                              {isSaving ? 'Saving...' : 'Save Answer'}
                            </button>
                          </div>
                        )}
                      </div>
                    );
                  })
                )}
              </div>
            )}

            {reqSubTab === 'sources' && id && (
              <SupportingMaterialsPanel
                mode="project"
                projectId={id}
                existingSources={detail.sources}
                currentUserId={user?.id}
                currentUserRole="freelancer"
                onProjectSourcesUpdated={() => void loadAll()}
                onRunAnalysis={handleRerunAnalysis}
                analyzing={busyAction === 'analyse'}
              />
            )}

            {reqSubTab === 'briefdna' && id && (
              <BriefDNAPanel
                projectId={id}
                viewerRole="freelancer"
                onGraphUpdated={() => void loadAll(true)}
              />
            )}
          </div>
        )}

        {/* ===================================================================== */}
        {/* SECTION 3: ALIGNMENT (Brief & Approval + AlignAI Expectation Twin)    */}
        {/* ===================================================================== */}
        {section === 'alignment' && (
          <div className="space-y-5">
            <div className="inline-flex flex-wrap gap-1.5 bg-white p-1.5 rounded-full border border-[#E3E1DC]">
              <button
                type="button"
                onClick={() => setAlignSubTab('brief')}
                className={`px-4 py-1.5 rounded-full text-xs font-bold cursor-pointer transition-colors ${
                  alignSubTab === 'brief' ? 'bg-[#4565EF] text-white' : 'text-[#404040] hover:bg-[#F8F7F2]'
                }`}
              >
                Project Brief &amp; Mutual Approval ({detail.briefs.length})
              </button>
              <button
                type="button"
                onClick={() => setAlignSubTab('alignai')}
                className={`px-4 py-1.5 rounded-full text-xs font-bold cursor-pointer transition-colors ${
                  alignSubTab === 'alignai' ? 'bg-[#4565EF] text-white' : 'text-[#404040] hover:bg-[#F8F7F2]'
                }`}
              >
                AlignAI · Expectation Twin &amp; Scope Mediator
              </button>
              <button
                type="button"
                onClick={() => setAlignSubTab('simulator')}
                className={`px-4 py-1.5 rounded-full text-xs font-bold cursor-pointer transition-colors ${
                  alignSubTab === 'simulator' ? 'bg-[#2F5D50] text-white' : 'text-[#404040] hover:bg-[#F8F7F2]'
                }`}
              >
                Scope Simulator · What-If CPM
              </button>
            </div>

            {alignSubTab === 'brief' && !latestBrief && (
              <div className="editorial-card p-8 text-center space-y-3">
                <h2 className="text-lg font-bold text-[#171717]">No Project Brief Generated Yet</h2>
                <p className="text-xs text-[#646464]">
                  Run AI analysis to generate Draft v1 from your verified requirements and supporting materials.
                </p>
                <button
                  type="button"
                  disabled={busyAction === 'analyse'}
                  onClick={handleRerunAnalysis}
                  className="inline-flex items-center gap-2 px-5 py-2.5 rounded-full bg-[#4565EF] hover:bg-[#3251DB] disabled:opacity-50 text-white text-xs font-bold cursor-pointer"
                >
                  <RefreshCw className={`w-3.5 h-3.5 ${busyAction === 'analyse' ? 'animate-spin' : ''}`} />
                  {busyAction === 'analyse' ? 'Generating Brief...' : 'Generate Project Brief'}
                </button>
              </div>
            )}

            {alignSubTab === 'brief' && latestBrief && (
              <div className="space-y-6">
                {/* Explicit Approval Status & Freelancer Approval Control */}
                <div className="editorial-card p-6 space-y-4">
                  <div className="flex flex-wrap items-center justify-between gap-4">
                    <div className="space-y-1">
                      <div className="flex flex-wrap items-center gap-2.5">
                        <h2 className="text-lg font-bold text-[#171717]">{latestBrief.label}</h2>
                        <span className={`inline-flex px-3 py-1 rounded-full border text-xs font-bold ${latestStageBadge.classes}`}>
                          {latestStageBadge.label}
                        </span>
                      </div>
                      <p className="text-xs text-[#646464] font-mono">
                        Content Hash: {latestBrief.content_hash.slice(0, 16)}… · Approvals: {latestBrief.approvals.length}/2
                        {latestBrief.approvals.length > 0 &&
                          ` (${latestBrief.approvals.map((a) => `${a.user_name} [${a.user_role}]`).join(', ')})`}
                      </p>
                      <div className="flex flex-wrap gap-3 text-xs pt-1">
                        <span className={freelancerApprovedLatest ? 'text-[#14532D] font-bold' : 'text-[#646464]'}>
                          {freelancerApprovedLatest ? '✓ Freelancer approved' : '○ Freelancer approval pending'}
                        </span>
                        <span className={customerApprovedLatest ? 'text-[#14532D] font-bold' : 'text-[#646464]'}>
                          {customerApprovedLatest ? '✓ Customer approved' : '○ Customer approval pending'}
                        </span>
                      </div>
                    </div>

                    <div className="flex flex-wrap items-center gap-2">
                      {latestBriefStage === 'mutually_approved' ? (
                        <span className="inline-flex items-center gap-1.5 px-4 py-2.5 rounded-full bg-[#EBF9F0] border-2 border-[#5AC484] text-[#14532D] text-xs font-bold">
                          <CheckCircle2 className="w-4 h-4 text-[#15803D]" />
                          Mutually approved — ready for execution.
                        </span>
                      ) : freelancerApprovedLatest ? (
                        <span className="inline-flex items-center gap-1.5 px-4 py-2.5 rounded-full bg-[#FEF9E7] border border-[#FFC83D] text-[#78350F] text-xs font-bold">
                          <ShieldCheck className="w-4 h-4" />
                          Freelancer approved. Awaiting customer approval.
                        </span>
                      ) : latestBriefStage === 'superseded' ? (
                        <span className="px-4 py-2 rounded-full bg-[#F0EFEA] text-[#646464] text-xs font-bold">
                          Superseded
                        </span>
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
                          : briefFeedback.kind === 'success'
                          ? 'bg-[#EBF9F0] border-[#5AC484] text-[#14532D]'
                          : 'bg-[#EEF2FF] border-[#4565EF]/40 text-[#1E3A8A]'
                      }`}
                    >
                      {briefFeedback.message}
                    </div>
                  )}
                </div>

                <BriefEditor
                  brief={latestBrief.content_json}
                  questions={detail.questions}
                  markdownValue={latestBrief.markdown_text}
                  onSaveMarkdown={(md) => handleSaveBrief(latestBrief.id, md)}
                  saving={busyAction === `save-brief:${latestBrief.id}`}
                />

                {/* Version History */}
                <div className="editorial-card p-6 space-y-3">
                  <h3 className="text-sm font-bold text-[#171717]">Brief Version History ({detail.briefs.length})</h3>
                  <div className="space-y-2">
                    {detail.briefs.map((bv) => {
                      const st = formatBriefStageBadge(deriveBriefApprovalStage(bv));
                      return (
                        <div key={bv.id} className="p-3.5 rounded-2xl border border-[#E3E1DC] bg-[#F8F7F2] flex flex-wrap items-center justify-between gap-2 text-xs">
                          <div className="flex flex-wrap items-center gap-2">
                            <span className="font-bold text-[#171717]">{bv.label}</span>
                            <span className={`px-2.5 py-0.5 rounded-full border text-[11px] font-bold ${st.classes}`}>
                              {st.label}
                            </span>
                            <span className="text-[#646464]">by {bv.created_by_label}</span>
                          </div>
                          <span className="font-mono text-[#646464]">
                            Approvals: {bv.approvals.map((a) => a.user_role).join(' + ') || 'None'} · Hash {bv.content_hash.slice(0, 10)}
                          </span>
                        </div>
                      );
                    })}
                  </div>
                </div>
              </div>
            )}

            {alignSubTab === 'alignai' && id && (
              <AlignAIPanel projectId={id} onUpdated={() => void loadAll()} />
            )}

            {alignSubTab === 'simulator' && id && (
              <ScopeSimulatorPanel
                projectId={id}
                viewerRole="freelancer"
                tasks={tasks}
                onSubmittedForApproval={() => void loadAll()}
              />
            )}
          </div>
        )}

        {/* ===================================================================== */}
        {/* SECTION 4: EXECUTION (BriefSync Plan & Tasks + DoneProof Verification)*/}
        {/* ===================================================================== */}
        {section === 'execution' && (
          <div className="space-y-6">
            <div className="inline-flex flex-wrap gap-1.5 bg-white p-1.5 rounded-full border border-[#E3E1DC]">
              <button
                type="button"
                onClick={() => setExecSubTab('plan')}
                className={`px-4 py-1.5 rounded-full text-xs font-bold cursor-pointer transition-colors ${
                  execSubTab === 'plan' ? 'bg-[#4565EF] text-white' : 'text-[#404040] hover:bg-[#F8F7F2]'
                }`}
              >
                BriefSync · Execution Plan &amp; Tasks ({tasks.length})
              </button>
              <button
                type="button"
                onClick={() => setExecSubTab('doneproof')}
                className={`px-4 py-1.5 rounded-full text-xs font-bold cursor-pointer transition-colors ${
                  execSubTab === 'doneproof' ? 'bg-[#2F5D50] text-white' : 'text-[#404040] hover:bg-[#F8F7F2]'
                }`}
              >
                DoneProof · Delivery Verification &amp; Acceptance
              </button>
            </div>

            {execSubTab === 'doneproof' && id && (
              <DoneProofPanel
                projectId={id}
                viewerRole="freelancer"
                onAcceptanceUpdated={() => void loadAll()}
              />
            )}

            {execSubTab === 'plan' && (
            <div className="space-y-6">
            <div className="editorial-card p-6 space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-4">
                <div className="flex-1 min-w-[240px]">
                  <div className="flex items-center justify-between text-sm font-bold text-[#171717] mb-1.5">
                    <span>Actual Project Execution Progress (Persisted Weighted Tasks)</span>
                    <span className="text-lg font-extrabold text-[#15803D]">{detail.progress.execution_progress_pct}%</span>
                  </div>
                  <div className="w-full h-3.5 bg-[#F0EFEA] rounded-full overflow-hidden border border-[#E3E1DC]">
                    <div
                      className="h-full bg-[#5AC484] rounded-full transition-all"
                      style={{ width: `${detail.progress.execution_progress_pct}%` }}
                    />
                  </div>
                  <p className="text-xs text-[#646464] mt-1.5">
                    {detail.progress.completed_tasks}/{detail.progress.total_tasks} completed ·{' '}
                    {detail.progress.in_progress_tasks} in progress · {detail.progress.blocked_tasks} blocked ·{' '}
                    {detail.progress.pending_tasks} not started
                  </p>
                </div>

                <button
                  type="button"
                  disabled={busyAction === 'generate-plan'}
                  onClick={handleGeneratePlan}
                  className="inline-flex items-center gap-1.5 px-5 py-2.5 rounded-full bg-[#4565EF] hover:bg-[#3251DB] disabled:opacity-50 text-white text-xs font-bold cursor-pointer"
                >
                  {busyAction === 'generate-plan' ? <Loader2 className="w-4 h-4 animate-spin" /> : <Sparkles className="w-4 h-4" />}
                  {busyAction === 'generate-plan' ? 'Generating Plan...' : 'Generate AI Execution Plan'}
                </button>
              </div>

              {execFeedback && (
                <div
                  role={execFeedback.kind === 'error' ? 'alert' : 'status'}
                  className={`p-3.5 rounded-2xl border text-xs font-semibold ${
                    execFeedback.kind === 'error'
                      ? 'bg-[#FEF2F2] border-[#FCA5A5] text-[#991B1B]'
                      : execFeedback.kind === 'success'
                      ? 'bg-[#EBF9F0] border-[#5AC484] text-[#14532D]'
                      : 'bg-[#EEF2FF] border-[#4565EF]/40 text-[#1E3A8A]'
                  }`}
                >
                  {execFeedback.message}
                </div>
              )}
            </div>

            {milestones.length > 0 && (
              <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
                {milestones.map((m) => (
                  <div key={m.id} className="editorial-card p-4 space-y-2">
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-xs font-bold text-[#4565EF]">Milestone {m.sequence_order}</span>
                      <select
                        aria-label={`Milestone status for ${m.title}`}
                        disabled={busyAction === `ms:${m.id}`}
                        value={m.status}
                        onChange={(e) => handleMilestoneStatus(m, e.target.value as MilestoneItem['status'])}
                        className="rounded-lg border border-[#E3E1DC] bg-[#F8F7F2] px-2 py-1 text-[11px] font-bold text-[#171717]"
                      >
                        <option value="not_started">Not Started</option>
                        <option value="in_progress">In Progress</option>
                        <option value="completed">Completed</option>
                      </select>
                    </div>
                    <h4 className="font-bold text-[#171717] text-sm">{m.title}</h4>
                    <p className="text-xs text-[#646464]">{m.description}</p>
                  </div>
                ))}
              </div>
            )}

            {/* Add Task + Tasks Progress Updater */}
            <div className="editorial-card p-6 space-y-5">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h3 className="font-bold text-[#171717] text-base">Update Progress · Project Tasks ({tasks.length})</h3>
                <span className="text-xs text-[#646464]">Changes sync immediately to the Customer Portal</span>
              </div>

              <form onSubmit={handleAddTask} className="grid grid-cols-1 md:grid-cols-12 gap-2.5 bg-[#F8F7F2] p-4 rounded-2xl border border-[#E3E1DC]">
                <input
                  type="text"
                  required
                  value={newTaskTitle}
                  onChange={(e) => setNewTaskTitle(e.target.value)}
                  placeholder="New task title..."
                  className="md:col-span-4 rounded-xl border border-[#E3E1DC] bg-white px-3 py-2 text-sm"
                />
                <input
                  type="text"
                  value={newTaskDesc}
                  onChange={(e) => setNewTaskDesc(e.target.value)}
                  placeholder="Description / acceptance check..."
                  className="md:col-span-4 rounded-xl border border-[#E3E1DC] bg-white px-3 py-2 text-sm"
                />
                <select
                  value={newTaskMs}
                  onChange={(e) => setNewTaskMs(e.target.value)}
                  className="md:col-span-2 rounded-xl border border-[#E3E1DC] bg-white px-2.5 py-2 text-xs"
                >
                  <option value="">No milestone</option>
                  {milestones.map((m) => (
                    <option key={m.id} value={m.id}>
                      M{m.sequence_order}: {m.title.slice(0, 18)}
                    </option>
                  ))}
                </select>
                <button
                  type="submit"
                  disabled={busyAction === 'add-task'}
                  className="md:col-span-2 inline-flex items-center justify-center gap-1 rounded-full bg-[#171717] hover:bg-[#4565EF] text-white text-xs font-bold py-2 disabled:opacity-50 cursor-pointer"
                >
                  <Plus className="w-3.5 h-3.5" /> Add Task
                </button>
              </form>

              {tasks.length === 0 ? (
                <div className="p-6 rounded-2xl bg-[#F8F7F2] border border-[#E3E1DC] text-center space-y-2">
                  <p className="text-sm text-[#646464]">No tasks yet. Generate an AI execution plan or add your first task above.</p>
                </div>
              ) : (
                <div className="space-y-3">
                  {tasks.map((t) => {
                    const isUpdating = busyAction === `task:${t.id}`;
                    return (
                      <div key={t.id} className="p-4 rounded-2xl border border-[#E3E1DC] bg-[#F8F7F2]/60 space-y-3">
                        <div className="flex flex-wrap items-center justify-between gap-3">
                          <div className="min-w-[220px] flex-1">
                            <div className="flex items-center gap-2 flex-wrap">
                              <span className="font-bold text-sm text-[#171717]">{t.title}</span>
                              <StatusBadge status={t.status} />
                              {t.is_ai_suggested && (
                                <span className="text-[10px] font-bold px-2 py-0.5 rounded-full bg-[#EEF2FF] text-[#4565EF]">
                                  AI-Suggested
                                </span>
                              )}
                            </div>
                            {t.description && <p className="text-xs text-[#646464] mt-0.5">{t.description}</p>}
                            <div className="flex flex-wrap gap-2 mt-1 text-[11px] text-[#646464]">
                              <span>Weight: <strong>{t.weight}</strong></span>
                              {t.depends_on && t.depends_on.length > 0 && (
                                <span>· Dependencies: <strong>{t.depends_on.length}</strong></span>
                              )}
                              {t.acceptance_check && (
                                <span>· Acceptance: <em>{t.acceptance_check}</em></span>
                              )}
                              {t.required_customer_input && (
                                <span className="text-[#B45309]">· Needs client: {t.required_customer_input}</span>
                              )}
                            </div>
                          </div>

                          <div className="flex flex-wrap items-center gap-2">
                            <select
                              aria-label={`Status for ${t.title}`}
                              disabled={isUpdating}
                              value={t.status}
                              onChange={(e) => handleTaskUpdate(t, e.target.value as TaskItem['status'])}
                              className="rounded-xl border border-[#171717] bg-white px-2.5 py-1.5 text-xs font-bold text-[#171717]"
                            >
                              <option value="not_started">Not Started</option>
                              <option value="in_progress">In Progress</option>
                              <option value="blocked">Blocked</option>
                              <option value="under_review">Under Review</option>
                              <option value="completed">Completed</option>
                            </select>

                            {t.status !== 'completed' && (
                              <button
                                type="button"
                                disabled={isUpdating}
                                onClick={() => handleTaskUpdate(t, 'completed', true)}
                                className="px-3 py-1.5 rounded-full bg-[#EBF9F0] border border-[#5AC484] hover:bg-[#5AC484] text-[#14532D] text-xs font-bold cursor-pointer"
                              >
                                Mark Completed
                              </button>
                            )}
                            {t.status !== 'blocked' && (
                              <button
                                type="button"
                                disabled={isUpdating}
                                onClick={() => handleTaskUpdate(t, 'blocked', true)}
                                className="px-3 py-1.5 rounded-full bg-[#FEF2F2] border border-[#FCA5A5] text-[#991B1B] text-xs font-bold cursor-pointer"
                              >
                                Mark Blocked
                              </button>
                            )}
                            <button
                              type="button"
                              disabled={busyAction === `del-task:${t.id}`}
                              onClick={() => handleDeleteTask(t.id)}
                              className="p-1.5 text-[#646464] hover:text-[#DC2626] cursor-pointer"
                              aria-label="Delete task"
                            >
                              <Trash2 className="w-4 h-4" />
                            </button>
                          </div>
                        </div>

                        {/* Optional Progress Note per Task */}
                        <div className="flex gap-2">
                          <input
                            type="text"
                            value={taskNotes[t.id] || ''}
                            onChange={(e) => setTaskNotes((p) => ({ ...p, [t.id]: e.target.value }))}
                            placeholder="Add a progress note visible to the customer (optional)..."
                            className="flex-1 rounded-xl border border-[#E3E1DC] bg-white px-3 py-1.5 text-xs"
                          />
                          <button
                            type="button"
                            disabled={isUpdating || !(taskNotes[t.id] || '').trim()}
                            onClick={() => handleTaskUpdate(t, t.status, true)}
                            className="px-3.5 py-1.5 rounded-full bg-[#171717] hover:bg-[#4565EF] disabled:opacity-40 text-white text-xs font-bold cursor-pointer"
                          >
                            {isUpdating ? 'Saving...' : 'Post Note'}
                          </button>
                        </div>
                      </div>
                    );
                  })}
                </div>
              )}
            </div>
            </div>
            )}
          </div>
        )}

        {/* ===================================================================== */}
        {/* SECTION 5: COLLABORATION (Invite, Comments/Feedback, Changes, BriefAI) */}
        {/* ===================================================================== */}
        {section === 'collaboration' && (
          <div className="space-y-5">
            <div className="inline-flex flex-wrap gap-1.5 bg-white p-1.5 rounded-full border border-[#E3E1DC]">
              {[
                { id: 'invite', label: 'Customer Invitation' },
                { id: 'comments', label: `Comments & Feedback (${comments.length})` },
                { id: 'changes', label: `Change Requests (${changes.length})` },
                { id: 'assistant', label: 'BriefAI Assistant' },
              ].map((sub) => (
                <button
                  key={sub.id}
                  type="button"
                  onClick={() => setCollabSubTab(sub.id as CollabSubTab)}
                  className={`px-4 py-1.5 rounded-full text-xs font-bold cursor-pointer transition-colors ${
                    collabSubTab === sub.id ? 'bg-[#4565EF] text-white' : 'text-[#404040] hover:bg-[#F8F7F2]'
                  }`}
                >
                  {sub.label}
                </button>
              ))}
            </div>

            {collabFeedback && (
              <div
                role={collabFeedback.kind === 'error' ? 'alert' : 'status'}
                className={`p-3.5 rounded-2xl border text-xs font-semibold ${
                  collabFeedback.kind === 'error'
                    ? 'bg-[#FEF2F2] border-[#FCA5A5] text-[#991B1B]'
                    : 'bg-[#EBF9F0] border-[#5AC484] text-[#14532D]'
                }`}
              >
                {collabFeedback.message}
              </div>
            )}

            {collabSubTab === 'invite' && (
              <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
                <div className="lg:col-span-6 editorial-card p-6 space-y-4">
                  <h2 className="text-lg font-bold text-[#171717] flex items-center gap-2">
                    <Link2 className="w-5 h-5 text-[#4565EF]" />
                    Generate Secure Customer Invitation
                  </h2>
                  <p className="text-xs text-[#646464]">
                    Share the one-time link via WhatsApp, email, or chat. Links are single-use, time-limited, and revocable.
                  </p>
                  <form onSubmit={handleCreateInvite} className="space-y-3">
                    <div>
                      <label className="block text-xs font-bold text-[#404040] mb-1">Customer Name</label>
                      <input
                        type="text"
                        value={inviteName}
                        onChange={(e) => setInviteName(e.target.value)}
                        placeholder="Client name"
                        className="w-full rounded-xl border border-[#E3E1DC] bg-[#F8F7F2] px-3.5 py-2 text-sm"
                      />
                    </div>
                    <div>
                      <label className="block text-xs font-bold text-[#404040] mb-1">
                        Restrict to Customer Email (recommended)
                      </label>
                      <input
                        type="email"
                        value={inviteEmail}
                        onChange={(e) => setInviteEmail(e.target.value)}
                        placeholder="client@example.com"
                        className="w-full rounded-xl border border-[#E3E1DC] bg-[#F8F7F2] px-3.5 py-2 text-sm"
                      />
                    </div>
                    <div>
                      <label htmlFor="invite-passcode-input" className="block text-xs font-bold text-[#404040] mb-1">
                        Shared Invitation Passcode (optional, min 4 chars)
                      </label>
                      <input
                        id="invite-passcode-input"
                        type="password"
                        minLength={4}
                        value={invitePasscode}
                        onChange={(e) => setInvitePasscode(e.target.value)}
                        placeholder="Optional access code shared separately"
                        className="w-full rounded-xl border border-[#E3E1DC] bg-[#F8F7F2] px-3.5 py-2 text-sm"
                      />
                    </div>
                    <button
                      type="submit"
                      disabled={busyAction === 'create-invite'}
                      className="w-full py-2.5 rounded-full bg-[#4565EF] hover:bg-[#3251DB] disabled:opacity-50 text-white text-xs font-bold cursor-pointer"
                    >
                      {busyAction === 'create-invite' ? 'Generating...' : 'Generate Invitation Link'}
                    </button>
                  </form>

                  {latestInviteUrl && (
                    <div className="p-4 rounded-2xl bg-[#EBF9F0] border border-[#5AC484] space-y-2">
                      <div className="text-xs font-bold text-[#14532D]">
                        One-Time Invitation Link Ready (copy &amp; send to your client):
                      </div>
                      <div className="flex items-center gap-2">
                        <input
                          type="text"
                          readOnly
                          value={latestInviteUrl}
                          className="flex-1 rounded-xl border border-[#5AC484] bg-white px-3 py-1.5 text-xs font-mono"
                        />
                        <button
                          type="button"
                          onClick={async () => {
                            try {
                              if (navigator.clipboard?.writeText) {
                                await navigator.clipboard.writeText(latestInviteUrl);
                              } else {
                                throw new Error('Clipboard API unavailable');
                              }
                            } catch {
                              const tmp = document.createElement('textarea');
                              tmp.value = latestInviteUrl;
                              tmp.style.position = 'fixed';
                              tmp.style.opacity = '0';
                              document.body.appendChild(tmp);
                              tmp.focus();
                              tmp.select();
                              document.execCommand('copy');
                              document.body.removeChild(tmp);
                            }
                            setCopiedInvite(true);
                            setTimeout(() => setCopiedInvite(false), 2000);
                          }}
                          className="inline-flex items-center gap-1 px-3.5 py-1.5 rounded-full bg-[#171717] text-white text-xs font-bold cursor-pointer"
                        >
                          {copiedInvite ? <Check className="w-3.5 h-3.5 text-[#5AC484]" /> : <Copy className="w-3.5 h-3.5" />}
                          {copiedInvite ? 'Copied' : 'Copy'}
                        </button>
                      </div>
                    </div>
                  )}
                </div>

                <div className="lg:col-span-6 editorial-card p-6 space-y-3">
                  <h3 className="text-base font-bold text-[#171717]">Active &amp; Past Invitations ({invitations.length})</h3>
                  {invitations.length === 0 ? (
                    <p className="text-xs text-[#646464]">No invitations issued yet.</p>
                  ) : (
                    <div className="space-y-2.5">
                      {invitations.map((inv) => (
                        <div key={inv.id} className="p-3.5 rounded-2xl border border-[#E3E1DC] bg-[#F8F7F2] flex items-center justify-between gap-2 text-xs">
                          <div>
                            <div className="font-bold text-[#171717]">
                              {inv.recipient_email || inv.recipient_name || 'Open project invite'}
                              {inv.passcode_protected && (
                                <span className="ml-2 px-2 py-0.5 rounded-full bg-[#EEF2FF] text-[#1E3A8A] text-[10px] font-bold">
                                  Passcode protected
                                </span>
                              )}
                            </div>
                            <div className="text-[#646464]">Status: {inv.status}</div>
                          </div>
                          {(inv.status === 'active' || inv.status === 'pending') && (
                            <button
                              type="button"
                              disabled={busyAction === `revoke:${inv.id}`}
                              onClick={() => handleRevokeInvite(inv.id)}
                              className="px-3 py-1 rounded-full bg-[#FEF2F2] border border-[#FCA5A5] text-[#991B1B] font-bold cursor-pointer"
                            >
                              Revoke
                            </button>
                          )}
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              </div>
            )}

            {collabSubTab === 'comments' && (
              <div className="editorial-card p-6 space-y-5">
                <form onSubmit={handlePostComment} className="space-y-3">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <h2 className="text-base font-bold text-[#171717] flex items-center gap-2">
                      <MessageSquare className="w-4 h-4 text-[#4565EF]" />
                      Project Comments, Feedback &amp; Private Notes
                    </h2>
                    <div className="inline-flex rounded-full border border-[#E3E1DC] bg-[#F8F7F2] p-1 text-xs">
                      <button
                        type="button"
                        onClick={() => setCommentType('comment')}
                        className={`px-3 py-1 rounded-full font-bold cursor-pointer ${
                          commentType === 'comment' ? 'bg-[#171717] text-white' : 'text-[#404040]'
                        }`}
                      >
                        Shared Comment
                      </button>
                      <button
                        type="button"
                        onClick={() => setCommentType('private_note')}
                        className={`inline-flex items-center gap-1 px-3 py-1 rounded-full font-bold cursor-pointer ${
                          commentType === 'private_note' ? 'bg-[#581C87] text-white' : 'text-[#404040]'
                        }`}
                      >
                        <Lock className="w-3 h-3" /> Private Freelancer Note
                      </button>
                    </div>
                  </div>
                  <div className="flex gap-2">
                    <input
                      type="text"
                      value={commentText}
                      onChange={(e) => setCommentText(e.target.value)}
                      placeholder={
                        commentType === 'private_note'
                          ? 'Write a confidential note (strictly hidden from customer)...'
                          : 'Share a project comment or update with your customer...'
                      }
                      className="flex-1 rounded-xl border border-[#E3E1DC] bg-[#F8F7F2] focus:bg-white px-3.5 py-2 text-sm"
                    />
                    <button
                      type="submit"
                      disabled={busyAction === 'post-comment' || !commentText.trim()}
                      className="px-5 py-2 rounded-full bg-[#171717] hover:bg-[#4565EF] disabled:opacity-50 text-white text-xs font-bold cursor-pointer"
                    >
                      Post
                    </button>
                  </div>
                </form>

                <div className="space-y-2.5">
                  {comments.map((c) => (
                    <div
                      key={c.id}
                      className={`p-4 rounded-2xl border text-xs ${
                        c.visibility === 'freelancer_only'
                          ? 'bg-[#F7EFFB] border-[#C287D8]'
                          : 'bg-[#F8F7F2] border-[#E3E1DC]'
                      }`}
                    >
                      <div className="flex items-center justify-between gap-2 font-bold text-[#171717]">
                        <span>
                          {c.author_name} ({c.author_role})
                          {c.visibility === 'freelancer_only' && (
                            <span className="ml-2 px-2 py-0.5 rounded-full bg-[#581C87] text-white text-[10px]">
                              Freelancer Only
                            </span>
                          )}
                        </span>
                        <span className="text-[11px] font-normal text-[#646464]">
                          {new Date(c.created_at).toLocaleString()}
                        </span>
                      </div>
                      <p className="mt-1.5 text-sm text-[#171717]">{c.content}</p>
                    </div>
                  ))}
                </div>
              </div>
            )}

            {collabSubTab === 'changes' && (
              <div className="editorial-card p-6 space-y-4">
                <h2 className="text-base font-bold text-[#171717] flex items-center gap-2">
                  <GitPullRequest className="w-4 h-4 text-[#FF793E]" />
                  Scope Change Requests ({changes.length})
                </h2>
                {changes.length === 0 ? (
                  <p className="text-xs text-[#646464]">No scope change requests submitted yet.</p>
                ) : (
                  <div className="space-y-3">
                    {changes.map((ch) => (
                      <div key={ch.id} className="p-4 rounded-2xl border border-[#E3E1DC] bg-[#F8F7F2] space-y-2">
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <span className="font-bold text-sm text-[#171717]">{ch.request_text}</span>
                          <StatusBadge status={ch.status} />
                        </div>
                        <p className="text-xs text-[#404040]">{ch.impact_explanation}</p>
                        {ch.status === 'pending_review' && (
                          <div className="flex flex-wrap gap-2 pt-1">
                            <button
                              type="button"
                              disabled={busyAction === `change:${ch.id}`}
                              onClick={() => handleReviewChange(ch.id, 'accepted')}
                              className="px-4 py-1.5 rounded-full bg-[#15803D] text-white text-xs font-bold cursor-pointer"
                            >
                              Accept &amp; Create Revised Brief
                            </button>
                            <button
                              type="button"
                              disabled={busyAction === `change:${ch.id}`}
                              onClick={() => handleReviewChange(ch.id, 'clarification_requested')}
                              className="px-4 py-1.5 rounded-full bg-[#FEF9E7] border border-[#FFC83D] text-[#78350F] text-xs font-bold cursor-pointer"
                            >
                              Request Clarification
                            </button>
                            <button
                              type="button"
                              disabled={busyAction === `change:${ch.id}`}
                              onClick={() => handleReviewChange(ch.id, 'rejected')}
                              className="px-4 py-1.5 rounded-full bg-[#FEF2F2] border border-[#FCA5A5] text-[#991B1B] text-xs font-bold cursor-pointer"
                            >
                              Reject
                            </button>
                          </div>
                        )}
                      </div>
                    ))}
                  </div>
                )}
              </div>
            )}

            {collabSubTab === 'assistant' && (
              <div className="editorial-card p-6 space-y-4">
                <h2 className="text-base font-bold text-[#171717] flex items-center gap-2">
                  <Bot className="w-4 h-4 text-[#4565EF]" />
                  BriefAI Project Assistant (Authorized Project Memory)
                </h2>
                <form onSubmit={handleAskAssistant} className="flex gap-2">
                  <input
                    type="text"
                    value={assistantQ}
                    onChange={(e) => setAssistantQ(e.target.value)}
                    placeholder="Ask anything grounded in this project's sources, brief, or tasks..."
                    className="flex-1 rounded-xl border border-[#E3E1DC] bg-[#F8F7F2] focus:bg-white px-3.5 py-2 text-sm"
                  />
                  <button
                    type="submit"
                    disabled={busyAction === 'assistant' || !assistantQ.trim()}
                    className="px-5 py-2 rounded-full bg-[#4565EF] hover:bg-[#3251DB] disabled:opacity-50 text-white text-xs font-bold cursor-pointer"
                  >
                    {busyAction === 'assistant' ? 'Thinking...' : 'Ask BriefAI'}
                  </button>
                </form>
                <div className="space-y-3">
                  {assistantHistory.map((h, i) => (
                    <div key={i} className="p-4 rounded-2xl bg-[#F8F7F2] border border-[#E3E1DC] space-y-2 text-sm">
                      <div className="font-bold text-[#171717]">Q: {h.q}</div>
                      <p className="text-[#404040] whitespace-pre-wrap">{h.a}</p>
                      {h.sources && h.sources.length > 0 && (
                        <div className="flex flex-wrap gap-1.5 pt-1 border-t border-[#E3E1DC]">
                          {h.sources.slice(0, 4).map((s, si) => (
                            <span key={si} className="px-2.5 py-0.5 rounded-full bg-white border border-[#E3E1DC] text-[11px] text-[#646464]">
                              [{s.type}] {s.snippet.slice(0, 70)}…
                            </span>
                          ))}
                        </div>
                      )}
                    </div>
                  ))}
                </div>
              </div>
            )}
          </div>
        )}
      </main>
    </div>
  );
}
