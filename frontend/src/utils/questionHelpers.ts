import type { BriefApprovalStage, BriefVersionItem, ClarificationQuestion } from '../types/api';

/**
 * Determine whether Yes/No quick-answer buttons make semantic sense for a question.
 * Suppresses Yes/No on open-ended Wh-questions (What/Which/When/Where/Who/How/Budget/Date)
 * or explicit multiple-choice "X or Y?" questions where Yes/No would be confusing.
 */
export function shouldShowYesNoButtons(q: ClarificationQuestion): boolean {
  const txt = (q.simple_question || q.question || '').trim().toLowerCase();
  if (!txt) return false;

  // Open-ended Wh-questions or explicit choice questions should NOT show Yes/No
  if (/^(what|which|when|where|who|how|by what)\b/.test(txt)) return false;
  if (/\b(what exact|what budget|which language|which format|how many|how will|how would|by what)\b/.test(txt)) return false;
  if (/\bor\b[^?]{2,50}\?$/.test(txt) && !/\b(yes or no)\b/.test(txt)) return false;

  // Binary yes/no phrasing
  if (/^(should|do you|does|will you|will |are you|are |is |can we|would you like to include|need )\b/.test(txt)) {
    return true;
  }

  // If suggested options explicitly include Yes/No
  const opts = (q.suggested_options || []).map((o) => o.trim().toLowerCase());
  return opts.includes('yes') || opts.includes('no');
}

export function deriveBriefApprovalStage(bv: BriefVersionItem): BriefApprovalStage {
  if (bv.approval_stage) return bv.approval_stage;
  if (bv.status === 'superseded') return 'superseded';
  const roles = new Set((bv.approvals || []).map((a) => a.user_role));
  if (bv.status === 'approved' || (roles.has('freelancer') && roles.has('customer'))) {
    return 'mutually_approved';
  }
  if (roles.has('freelancer') && !roles.has('customer')) return 'awaiting_customer_approval';
  if (roles.has('customer') && !roles.has('freelancer')) return 'awaiting_freelancer_approval';
  return 'draft';
}

export function formatBriefStageBadge(stage: BriefApprovalStage): {
  label: string;
  classes: string;
} {
  switch (stage) {
    case 'mutually_approved':
      return {
        label: 'Mutually approved',
        classes: 'bg-[#EBF9F0] text-[#14532D] border-[#5AC484]',
      };
    case 'awaiting_customer_approval':
      return {
        label: 'Awaiting customer approval',
        classes: 'bg-[#FEF9E7] text-[#78350F] border-[#FFC83D]',
      };
    case 'awaiting_freelancer_approval':
      return {
        label: 'Awaiting freelancer approval',
        classes: 'bg-[#EEF2FF] text-[#1E3A8A] border-[#4565EF]/50',
      };
    case 'superseded':
      return {
        label: 'Superseded',
        classes: 'bg-[#F0EFEA] text-[#646464] border-[#D4D2CB]',
      };
    default:
      return {
        label: 'Draft',
        classes: 'bg-white text-[#404040] border-[#171717]',
      };
  }
}

export function formatActivityLabel(action: string, details?: Record<string, unknown>): string {
  switch (action) {
    case 'project_created':
      return 'Project created';
    case 'question_answered':
      return `Clarification response recorded (${String(details?.question_code || 'Question')})`;
    case 'brief_approved':
      return `Brief v${String(details?.version || '')} approved by ${String(details?.role || 'participant')}`;
    case 'brief_updated':
      return 'Project brief draft updated';
    case 'brief_stale_approvals_invalidated':
      return 'Brief edited — prior single-party approval cleared for re-review';
    case 'brief_branched_from_approved':
      return `Revised Draft v${String(details?.new_version || '')} created from approved baseline`;
    case 'ai_plan_generated':
      return `AI Execution Plan generated (${String(details?.tasks || 0)} tasks)`;
    case 'task_progress_updated':
      return `Progress updated: ${String(details?.title || 'Task')} → ${String(details?.status || '').replace('_', ' ')}`;
    case 'alignai_perspective_submitted':
      return `${String(details?.role || 'Participant')} submitted independent AlignAI understanding`;
    case 'alignai_resolution_proposed':
      return 'AlignAI resolution proposed';
    case 'invitation_created':
      return 'Customer invitation link generated';
    case 'invitation_accepted':
      return 'Customer joined project workspace';
    default:
      return action.replace(/_/g, ' ');
  }
}
