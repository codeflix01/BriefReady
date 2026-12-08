import React from 'react';
import { CheckCircle2, AlertTriangle, XCircle, Clock, ShieldCheck, CircleDot, Ban } from 'lucide-react';

interface StatusBadgeProps {
  status: string;
  size?: 'sm' | 'md';
}

const CONFIG: Record<string, { label: string; cls: string; icon: React.ReactNode }> = {
  confirmed: {
    label: 'Confirmed',
    cls: 'bg-[#EBF9F0] text-[#14532D] border-[#5AC484]',
    icon: <CheckCircle2 className="w-3.5 h-3.5 text-[#15803D]" />,
  },
  unclear: {
    label: 'Unclear',
    cls: 'bg-[#FEF9E7] text-[#78350F] border-[#FFC83D]',
    icon: <AlertTriangle className="w-3.5 h-3.5 text-[#B45309]" />,
  },
  missing: {
    label: 'Missing',
    cls: 'bg-[#FEF2F2] text-[#991B1B] border-[#FCA5A5]',
    icon: <XCircle className="w-3.5 h-3.5 text-[#DC2626]" />,
  },
  negative_constraint: {
    label: 'Explicit Exclusion',
    cls: 'bg-[#F7EFFB] text-[#581C87] border-[#C287D8]',
    icon: <Ban className="w-3.5 h-3.5 text-[#7E22CE]" />,
  },
  approved: {
    label: 'Approved',
    cls: 'bg-[#EBF9F0] text-[#14532D] border-[#5AC484]',
    icon: <ShieldCheck className="w-3.5 h-3.5 text-[#15803D]" />,
  },
  completed: {
    label: 'Completed',
    cls: 'bg-[#EBF9F0] text-[#14532D] border-[#5AC484]',
    icon: <CheckCircle2 className="w-3.5 h-3.5 text-[#15803D]" />,
  },
  in_progress: {
    label: 'In Progress',
    cls: 'bg-[#EEF2FF] text-[#1E3A8A] border-[#4565EF]',
    icon: <CircleDot className="w-3.5 h-3.5 text-[#4565EF]" />,
  },
  active: {
    label: 'Active',
    cls: 'bg-[#EEF2FF] text-[#1E3A8A] border-[#4565EF]',
    icon: <CircleDot className="w-3.5 h-3.5 text-[#4565EF]" />,
  },
  under_review: {
    label: 'Under Review',
    cls: 'bg-[#F7EFFB] text-[#581C87] border-[#C287D8]',
    icon: <Clock className="w-3.5 h-3.5 text-[#7E22CE]" />,
  },
  awaiting_clarification: {
    label: 'Awaiting Clarification',
    cls: 'bg-[#FEF9E7] text-[#78350F] border-[#FFC83D]',
    icon: <Clock className="w-3.5 h-3.5 text-[#B45309]" />,
  },
  blocked: {
    label: 'Blocked',
    cls: 'bg-[#FEF2F2] text-[#991B1B] border-[#FCA5A5]',
    icon: <AlertTriangle className="w-3.5 h-3.5 text-[#DC2626]" />,
  },
  not_started: {
    label: 'Not Started',
    cls: 'bg-[#F8F7F2] text-[#404040] border-[#D4D2CC]',
    icon: <Clock className="w-3.5 h-3.5 text-[#646464]" />,
  },
  pending_review: {
    label: 'Pending Review',
    cls: 'bg-[#FEF9E7] text-[#78350F] border-[#FFC83D]',
    icon: <Clock className="w-3.5 h-3.5 text-[#B45309]" />,
  },
  accepted: {
    label: 'Accepted',
    cls: 'bg-[#EBF9F0] text-[#14532D] border-[#5AC484]',
    icon: <CheckCircle2 className="w-3.5 h-3.5 text-[#15803D]" />,
  },
  rejected: {
    label: 'Rejected',
    cls: 'bg-[#FEF2F2] text-[#991B1B] border-[#FCA5A5]',
    icon: <XCircle className="w-3.5 h-3.5 text-[#DC2626]" />,
  },
  draft: {
    label: 'Draft',
    cls: 'bg-[#F8F7F2] text-[#404040] border-[#D4D2CC]',
    icon: <Clock className="w-3.5 h-3.5 text-[#646464]" />,
  },
  superseded: {
    label: 'Superseded',
    cls: 'bg-[#F8F7F2] text-[#646464] border-[#E3E1DC]',
    icon: <Clock className="w-3.5 h-3.5 text-[#646464]" />,
  },
};

export function StatusBadge({ status, size = 'sm' }: StatusBadgeProps) {
  const key = status.toLowerCase();
  const cfg = CONFIG[key] || {
    label: status.replace(/_/g, ' '),
    cls: 'bg-[#F8F7F2] text-[#404040] border-[#E3E1DC]',
    icon: null,
  };
  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full border font-semibold capitalize ${
        size === 'sm' ? 'px-2.5 py-0.5 text-xs' : 'px-3.5 py-1 text-sm'
      } ${cfg.cls}`}
    >
      {cfg.icon}
      <span>{cfg.label}</span>
    </span>
  );
}
